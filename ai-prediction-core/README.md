# Delmonte: módulo de IA (k-NN)

Servicio de la parte de IA del sistema experto Delmonte. Corre aparte, en el puerto 8002, y el backend lo llama por HTTP.

```
Front ──► Back ──► Módulo IA (esta carpeta, :8002)
```

Corrige las horas que calculan las reglas de tiempo mirando cómo les fue a las reglas en obras parecidas ya terminadas. Devuelve un **factor de analogía**: 1,15 quiere decir "en obras parecidas las reglas se quedaron un 15 % cortas", y el backend multiplica las horas de las reglas por ese factor.

- Solo compara ítems del **mismo tipo de trabajo** y se activa con **3 comparables o más**. Con menos, devuelve factor 1 y confianza baja.
- El factor es la **mediana** de horas reales ÷ horas por reglas de los **3 vecinos más parecidos**, con topes entre 0,5 y 2.
- Hay dos niveles de factor:
  - un **factor por tarea**, para cada tarea que al menos 3 vecinos registraron por separado;
  - un **factor del ítem**, con los totales, que es el respaldo para las tareas sin datos.

  Así, si las reglas aciertan en corte pero se quedan cortas en soldadura, solo se corrige la soldadura.
- El historial puede venir en el pedido o, si no viene, se lee de la base (solo lectura): ítems de obras terminadas del mismo tipo de trabajo, armados igual que en el backend.

El contexto del proyecto y las decisiones están en [`docs/CONTEXTO_PROYECTO.md`](docs/CONTEXTO_PROYECTO.md).

## Cómo levantarlo

Lo normal es levantar todo junto desde la raíz del repositorio con `docker compose` (ver el [README principal](../README.md)). Para trabajar solo en este módulo:

```powershell
copy .env.example .env   # trae la DATABASE_URL de la base local del docker-compose del backend
npm install       # instala las dependencias de Python con uv
npm start         # API en http://localhost:8002, Swagger en /docs
npm test
npm run evaluar   # error con datos ficticios: reglas solas, factor del ítem y factor por tarea
```

## API

### `POST /api/v1/factor-analogia`

El backend llama una vez por ítem, después de calcular las reglas. En `datos/ejemplo_pedido.json` hay un pedido completo para pegar en `/docs`.

```json
{
  "item": {"id": 57, "tipo_trabajo": "porton", "cantidad": 1, "ancho_m": 3.5, "alto_m": 2.0,
           "caracteristicas": {"movimiento": "corredizo", "tipo_hoja": "reja"}},
  "historial": [
    {"item": {"id": 12, "tipo_trabajo": "porton", "...": "..."},
     "horas_reales": 31.5, "horas_reglas": 26.0, "registro_completo": true, "es_medido": true,
     "por_tarea": {
       "armado_soldadura": {"horas_reales": 14.0, "horas_reglas": 10.5},
       "pintura": {"horas_reales": 4.0, "horas_reglas": 4.2}
     }}
  ]
}
```

En `historial` van los ítems de cálculos **realizados** del mismo tipo.

**Sin `historial`** (o con `"historial": null`), el módulo lo lee de la base, con los mismos criterios que el backend (`HistorialRepositorio.comparables`):

- ítems de cálculos `terminado`, con `registro_completo` y del mismo `tipo_trabajo` (por código), excluyendo la obra del ítem a estimar (se busca por `item.id`);
- `horas_reales`: suma de `registro_horas`; `horas_reglas`: suma de `detalle_estimacion` de la última estimación `retroactiva` de cada obra;
- solo los ítems con las dos horas mayores que cero. Las obras sin retroactiva quedan afuera: este módulo no la genera (el backend sí, porque escribe en la base).

Una lista, aunque esté vacía, se usa tal cual y no se lee la base. Si hay que leerla y no se puede (base caída o `DATABASE_URL` vacía), responde `503`.

- **`horas_reglas`:** tiene que estar calculada con las **reglas vigentes** (estimación retroactiva), no con las de cuando se hizo la obra.
- **`registro_completo` y `es_medido`:** son opcionales y por defecto valen `true`. Con `es_medido: false` el ítem no se usa. Con `registro_completo: false` no se usa su total, pero sí las tareas que registró.
- **`por_tarea`:** opcional. Lleva las horas reales y de reglas de cada tarea que el registro separó, sumando todos los roles.

Respuesta:

```json
{
  "usa_knn": true,
  "factor_analogia": 1.15,
  "factor_min": 1.08,
  "factor_max": 1.22,
  "confianza": "media",
  "comparables": 12,
  "referencias": [{"item_historico_id": 12, "posicion": 1, "similitud": 0.82, "ratio": 1.21}],
  "factores_por_tarea": {
    "armado_soldadura": {"factor_analogia": 1.34, "factor_min": 1.25, "factor_max": 1.41,
                         "confianza": "media", "comparables": 8, "referencias": ["..."]},
    "corte": {"factor_analogia": 0.98, "...": "..."}
  },
  "motivo": "Corrección con los 3 ítems más parecidos de 12 comparables. Factor propio para: armado_soldadura, corte. El resto de las tareas usa el factor del ítem.",
  "version_modelo": "knn-1.1.0"
}
```

| Campo | Qué hace el backend con él |
|---|---|
| `factores_por_tarea` | En cada fila (tarea, rol), si la tarea está acá: `horas_reglas × su factor`. Se aplica igual a todos los roles de esa tarea |
| `factor_analogia` | En las filas cuya tarea no está en `factores_por_tarea`: `horas_reglas × factor`. Después, en todas las filas, el margen → `horas_sugeridas` |
| `factor_min`, `factor_max` | `horas_min` y `horas_max` = `horas_reglas × factor_min / factor_max`, con los de la tarea si los tiene. Vienen en `null` si no se usó k-NN |
| `usa_knn` | `metodo`: `reglas_knn` o `reglas` |
| `referencias` | Una fila en REFERENCIA por vecino; la pantalla las muestra (HU12) |
| `version_modelo` | Se guarda en ESTIMACION |
| `motivo` | Texto para mostrar, por ejemplo por qué no se usó k-NN |

Los errores vuelven como `422` (o `503` si no se pudo leer la base) con `{"detail": "mensaje"}`.

### `GET /api/v1/health`

Devuelve `{"status": "ok"}`. No toca la base: lo usan las sondas de Kubernetes.

### `GET /api/v1/health/db`

Hace `SELECT 1` en la base. Devuelve `{"status": "ok", "db": "ok"}`, o `503` si no se conecta.

## Estructura

Misma organización que el backend y el módulo determinista (clean architecture):

```
app/
├── main.py                       arranca FastAPI
├── core/config.py                configuración leída del .env
├── domain/knn.py                 el algoritmo: distancia, vecinos, factor, confianza (sin red ni base)
├── application/factor_analogia.py   caso de uso y configuración de cada versión del modelo
├── domain/proporcion_hueco.py    copia de la del backend, para armar el historial igual
├── infrastructure/db/            sesión y lectura del historial (solo lectura)
├── api/v1/                       endpoints: health y factor-analogia
└── evaluacion/                   datos ficticios y medición del error (herramientas, no API)
tests/                            pytest
datos/                            historial ficticio y un pedido de ejemplo
docs/CONTEXTO_PROYECTO.md         contexto y decisiones
```

Las llamadas a la API de Claude van solo en `infrastructure/`, nunca desde un endpoint. En los tests se mockean.

## Datos ficticios

`app/evaluacion/sinteticos.py` genera un historial de 188 ítems de 15 tipos, con los campos y valores cerrados del contrato (`npm run ficticios` lo guarda en `datos/historial_ficticio.json`).

- **Horas "reales":** se arman tarea por tarea. Son las de unas reglas gruesas, multiplicadas por un sesgo según lo que esas reglas no miran y por un ruido del 7 %. Cada sesgo pega en tareas distintas: TIG en soldadura y pulido, altura en colocación, galvanizado afuera en pintura, movimiento basculante en armado y colocación.
- **Horas por tarea:** el 60 % de las obras las trae separadas y el resto solo el total, como pasa en el cuaderno.
- **Tipos con pocos ítems:** banco, parrilla, chimenea, frente de parrillero y rejilla tienen menos de 3, para ver también el caso sin k-NN.

**Sirven para probar el mecanismo y armar la demo, no para medir cuánto acierta con obras reales.** Cada ítem lleva `"ficticio": true`.

## Para cambiar el modelo

Si se cambian pesos, k, topes o umbrales en `Config`:

1. Subir `VERSION_MODELO` en `app/domain/knn.py`.
2. Registrar la configuración en `CONFIGURACIONES` de `app/application/factor_analogia.py`.

Así cada estimación guardada sabe con qué modelo se calculó.
