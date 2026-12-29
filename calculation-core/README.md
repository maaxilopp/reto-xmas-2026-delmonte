# Delmonte: módulo determinista

Motor del sistema experto que estima las horas-persona de mano de obra de un ítem de la herrería Delmonte. Es un servicio aparte: el backend lo llama por HTTP y él devuelve las horas sugeridas.

```
Front ──► Back ──► Módulo determinista (esta carpeta, :8001) ──► PostgreSQL (solo lectura)
```

## Cómo calcula

1. **Reglas de Delmonte.** Por cada tarea: `H = (T + Q·C) · F / 60`, donde T es el tiempo fijo en minutos, Q la cantidad, C los minutos por unidad y F el factor de complejidad.
2. **Qué cuenta la regla (Q).** Q sale de `se_cuenta_por` y de los datos del ítem que manda el backend: uniones, metros, m², piezas, herrajes, anclajes, `n_cortes`, `perforaciones`, `metros_soldadura` o los km del traslado. Los totales del ítem se usan tal cual; las medidas de una unidad (`ancho_m`, `alto_m`) y las características (`escalones`, `descansos`…) se multiplican por la cantidad. Si falta el dato, la tarea no se calcula y se informa en `sin_calcular`: no se toma como 0.
3. **Horas por rol.** Cada regla tiene minutos por unidad de `oficial`, `medio_oficial` y `peon`, y se calculan por separado (no se suman en un solo número). `T` se cuenta una sola vez por regla y va al rol de mayor categoría que participa (oficial, después medio oficial, después peón; si ninguno tiene minutos, al oficial). Un rol sin minutos no participa y no aparece. Ejemplo: T = 30, 10 uniones, oficial 8 min y peón 3 min, F = 1 → oficial (30 + 10·8)/60 = 1,83 h; peón (10·3)/60 = 0,5 h.
4. **Margen.** Este módulo devuelve las horas **sin margen**. El margen (`margen_error_pct`) lo suma el backend después del factor de IA, sobre las horas y no sobre el precio. Solo el formato viejo de un ítem (`item`/`tareas`) sigue devolviendo `horas_sugeridas` con margen, por compatibilidad: usá `items`.
5. **Rango mínimo–máximo por reglas y por rol.** Es determinista y sale de la misma regla, variando solamente los minutos por unidad (`C`) de soldadura de cada rol. La preparación (`T`) no cambia y queda en el mismo rol:

   ```
   Mínimo = (T + Q · C · rango_min) · F / 60
   Máximo = (T + Q · C · rango_max) · F / 60
   ```

   En una regla con desglose por rol, el rango se calcula rol por rol con esa fórmula y `T` solo en el rol de mayor categoría; el total es la suma de los roles. En una regla manual (sin desglose por rol) el rango sale de la regla completa y `horas_por_rol` queda vacío: no se inventa un rol. Los roles suman las horas normales y también los mínimos y máximos.

   Los factores se leen de la tabla `parametro` (no están escritos en el código):

   | Proceso | Mínimo | Máximo | Claves en `parametro` |
   |---|---|---|---|
   | Electrodo | 0,75 | 1,5 | `rango_min_electrodo`, `rango_max_electrodo` |
   | MIG | 0,83 | 1,25 | `rango_min_mig`, `rango_max_mig` |
   | TIG | 0,81 | 1,3 | `rango_min_tig`, `rango_max_tig` |

   Salen del porcentaje del tiempo que el soldador está soldando (TWI, Job Knowledge 96):
   electrodo 15–30 %, MIG 30–45 %, TIG 25–40 %; cada factor es el punto medio dividido por
   el extremo. En las demás tareas, o si el ítem no trae `proceso_soldadura`, mínimo = máximo =
   horas normales. El total del ítem es la suma de los mínimos y la suma de los máximos.

   Si el proceso es válido, las dos claves de rango tienen que existir y ser números finitos
   mayores que 0, con mínimo ≤ 1 ≤ máximo. Si falta una clave, no es un número válido o el
   mínimo supera al máximo, responde `422` indicando la clave del `parametro`: no se calcula
   en silencio con un valor inventado.

   El rango **no** usa el margen de error, ni factores de k-NN, ni la confianza del módulo de
   IA. El margen, donde se aplica (formato viejo), solo mueve `horas_sugeridas`.

Este módulo **no hace k-NN**. La comparación con trabajos anteriores la hace el módulo de IA (`ai-prediction-core/`): el backend le pide primero las horas a este módulo y después, si hay trabajos con qué comparar, le pide a la IA una estimación más precisa.

## Cómo levantarlo

```powershell
copy .env.example .env
npm install       # instala las dependencias de Python con uv (crea .venv, no hay que activarlo)
npm start         # API en http://localhost:8001, Swagger en /docs
npm test          # tests
```

Requiere Python 3.12+, [uv](https://docs.astral.sh/uv/) y Node.js. Sin Node: `uv sync` y `uv run fastapi dev app/main.py --port 8001`. Problemas comunes: ver [`backend/docs/INICIO.md`](../backend/docs/INICIO.md).

## Endpoints

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/v1/health` | Chequeo: `{"status":"ok"}` |
| POST | `/api/v1/estimaciones` | Recibe tareas, los datos del ítem y el margen (o, con `items`, todos los ítems del cálculo: ver más abajo); devuelve horas por tarea, horas por reglas, horas sugeridas, el rango mínimo–máximo (por tarea, por rol y total), el detalle de cada tarea y las que no se pudieron calcular. |

Ejemplo de request:

```json
{
  "tareas": [{"regla_id": 1}],
  "item": {"cantidad": 1, "uniones": 10, "ancho_m": 3.5, "alto_m": 2},
  "distancia_km": 12,
  "margen_error_pct": 10
}
```

El módulo lee las reglas por `regla_id` desde las tablas administradas por el backend (solo lectura): el tiempo fijo, los minutos por unidad y `se_cuenta_por`. Con esos datos y el ítem calcula Q. Las reglas inactivas se rechazan.

- `detalle`: una fila por tarea calculada, con la explicación estructurada (ver abajo), la cantidad contada, el texto `explicacion`, `horas_min`/`horas_max`, los factores de rango usados y `horas_por_rol`.
- `horas_por_rol` (en cada fila de `detalle` y en el total de la respuesta): horas por rol, sin margen, solo con los roles que participan; el total suma las tareas calculadas. En tareas manuales (con tiempos en el request) es `{}`. Ejemplo para `T = 30`, 10 uniones, oficial 8 min y peón 3 min: `"horas_por_rol": {"oficial": 1.8333, "peon": 0.5}`.
- `horas_min` y `horas_max`: rango total del ítem (suma de las tareas, calculado por rol cuando la regla trae el desglose). El margen solo mueve `horas_sugeridas`, no el rango.
- `sin_calcular`: lo que no se pudo calcular, con `tipo` y `motivo` (por ejemplo, `falta el dato 'uniones' del ítem`). No se reemplaza por 0.
- `no_aplica`: reglas que no corresponden a este ítem (`tipo`: `condicion_no_cumple` o `inactiva`). No son un error ni dejan el ítem `parcial`: ese trabajo puede no llevar la tarea.
- `parcial`: `true` solo si en `sin_calcular` hay un `dato_faltante`, una `ambigua` o una `condicion_invalida`. Es la señal para el k-NN: con `parcial: true` las horas por reglas están incompletas.

### Explicación de cada tarea calculada

Cada fila de `detalle` trae lo necesario para rehacer la cuenta `H = (T + Q·C) · F / 60`, por rol:

| Campo | Qué es |
|---|---|
| `tiempo_preparacion_min` | `T`, minutos de preparación de la regla (una sola vez) |
| `cantidad` | `Q`, lo que cuenta la regla (`se_cuenta_por`) |
| `minutos_por_unidad` | `C` total (suma de los roles) |
| `minutos_por_rol` | `C` de cada rol que participa |
| `rol_preparacion` | rol que lleva `T` (el de mayor categoría que participa); `null` si `T = 0` |
| `factor_complejidad` | `F` |
| `horas_por_rol` | horas obtenidas por rol, con `F` ya aplicado |
| `condicion` | texto de la condición de la regla (`null` si no tiene) |
| `condiciones` | cada parte de la condición con el valor del ítem que la cumplió: `campo`, `operador`, `valor_regla`, `valor_item` |
| `explicacion` | texto legible con la cuenta |

Tipos de `sin_calcular` y `no_aplica` (campo `tipo`; además `regla_id`, `tarea`, `motivo`, `condicion` y, en `ambigua`, `regla_ids` con las reglas empatadas):

| Lista | `tipo` | Cuándo | ¿`parcial`? |
|---|---|---|---|
| `sin_calcular` | `dato_faltante` | falta el dato para `Q` o un campo del ítem que la condición necesita | sí |
| `sin_calcular` | `ambigua` | dos reglas de la misma tarea empatan en especificidad: no se elige ninguna | sí |
| `sin_calcular` | `condicion_invalida` | la condición de la regla está mal escrita | sí |
| `sin_calcular` | `sin_regla` | ninguna regla de la tarea aplica a este ítem (el detalle está en `no_aplica`) | no |
| `no_aplica` | `condicion_no_cumple` | el ítem tiene el dato y no cumple la condición (p. ej. regla MIG en un ítem con electrodo) | no |
| `no_aplica` | `inactiva` | la regla está inactiva | no |

Ejemplo (reglas 1, 2 y 3 sembradas; ítem con `uniones: 10`, TIG, complejo, sin `n_cortes`), resumido:

```json
{
  "horas_reglas": 1.4083,
  "horas_por_rol": {"oficial": 1.4083},
  "parcial": true,
  "detalle": [{
    "regla_id": 2, "tarea": "soldadura", "se_cuenta_por": "uniones", "cantidad": 10.0,
    "horas": 1.4083, "horas_por_rol": {"oficial": 1.4083},
    "explicacion": "soldadura: 10 uniones → (15 + 10×5)×1.3/60 = 1.41 h | rango ...",
    "tiempo_preparacion_min": 15.0, "minutos_por_unidad": 5.0, "factor_complejidad": 1.3,
    "minutos_por_rol": {"oficial": 5.0}, "rol_preparacion": "oficial",
    "condicion": "proceso_soldadura=electrodo|tig",
    "condiciones": [{"campo": "proceso_soldadura", "operador": "=", "valor_regla": "electrodo|tig", "valor_item": "tig"}]
  }],
  "sin_calcular": [{"regla_id": 1, "tarea": "corte", "tipo": "dato_faltante",
                    "motivo": "falta el dato 'n_cortes' del ítem", "condicion": null, "regla_ids": []}],
  "no_aplica": [{"regla_id": 3, "tarea": "soldadura", "tipo": "condicion_no_cumple",
                 "motivo": "la condición de la regla no se cumple", "condicion": "proceso_soldadura=mig", "regla_ids": []}]
}
```

El total por rol (`horas_por_rol`) suma solo las tareas calculadas: una tarea sin calcular no aporta horas ni crea el rol.
- El formato previo con tiempos y `cantidad` incluidos en el request se conserva para clientes existentes; también admite `se_cuenta_por` en una tarea manual.

### Variables de las condiciones y campos nuevos del ítem

Las condiciones de `regla_tiempo.condicion` y `se_cuenta_por` solo aceptan variables de la lista cerrada de `app/domain/reglas.py` (`CAMPOS_PERMITIDOS`), alineada con las listas unificadas del backend (`app/domain/valores.py`, #41). Ya no existen `ramas`, `tipo_escalon`, `orientacion` ni `divisiones`; una regla que las use queda en `sin_calcular` con tipo `condicion_invalida`. Se agregaron, entre otras, `tramos`, `tipo_escalones`, `pilares`, `inclinacion`, `tipo_panel`, `chapa_doble`, `pano_fijo` y `caracol`.

- **Booleanos** (`chapa_doble`, `lleva_colocacion`, `pano_fijo`…): el valor es `true`/`false` o `si`/`no`. Ej.: `chapa_doble=true`.
- **`proporcion_hueco`** (campo plano del ítem, decimal de 0 a 1; fuera de rango responde `422`): fracción de las barras del ítem que son caño hueco. Se usa en condiciones para elegir regla: `proporcion_hueco>=0.5` (hueco) y `proporcion_hueco<0.5` (macizo) en dos reglas de la misma tarea. Si el ítem no lo trae, esas reglas no se calculan (`dato_faltante`).
- **`peso_kg`** (campo plano del ítem, total de todo el ítem en kg, `>= 0`): se puede usar en condiciones y en `se_cuenta_por`.
- **Recargo del traslado por peso.** Si la tabla `parametro` tiene `traslado_factor_peso_por_tonelada`, el F del traslado se multiplica por `1 + factor × peso_total_t`, donde `peso_total_t` es la suma de `peso_kg` de los ítems que reciben el traslado (con `lleva_colocacion: true`) dividida por 1000. Un `peso_kg` ausente cuenta como 0. Sin el parámetro no hay recargo. Un valor negativo o que no es número responde `422` nombrando la clave. Solo aplica en el formato `items`.

Ejemplo: traslado de 6 h, 2 t en total y factor 0,25 → F = 1 + 0,25 × 2 = 1,5 → 9 h.

### Varios ítems en un request (`items`)

`POST /api/v1/estimaciones` acepta todos los ítems de un cálculo. Con `items` la respuesta es por ítem más un bloque `calculo`, **sin margen** (el backend lo suma después). Con `items` no se envían `tareas`, `item` ni `margen_error_pct` (422): las tareas van dentro de cada ítem. El formato de un solo ítem de arriba sigue funcionando igual.

Request: `distancia_km` es de la obra. Cada ítem lleva el `id` que elige el backend (número o texto, único: si se repite, 422) y los mismos campos de `item`. `tareas` es opcional por ítem; sin tareas se aplican todas las reglas activas.

```json
{
  "distancia_km": 10,
  "items": [
    {"id": "reja", "uniones": 10, "lleva_colocacion": true},
    {"id": "porton", "uniones": 20, "lleva_colocacion": true, "tareas": [{"regla_id": 1}, {"regla_id": 2}]},
    {"id": "escalera", "lleva_colocacion": true}
  ]
}
```

Respuesta (con `detalle` resumido; cada fila de `detalle` es la misma que en el formato de un ítem, con la explicación estructurada, `horas_por_rol`, `horas_min` y `horas_max`):

```json
{
  "items": [
    {
      "id": "reja",
      "parcial": false,
      "horas_reglas": 1.0833,
      "horas_por_rol": {"oficial": 1.0833},
      "horas_min": 1.0833,
      "horas_max": 1.0833,
      "detalle": [{"regla_id": 1, "tarea": "soldadura", "cantidad": 10.0, "horas": 1.0833, "...": "..."}],
      "sin_calcular": [],
      "no_aplica": [],
      "traslado_asignado": {"horas": 2.3333, "horas_por_rol": {"oficial": 2.0, "peon": 0.3333}, "horas_min": 2.3333, "horas_max": 2.3333}
    },
    {"id": "porton", "parcial": false, "horas_reglas": 1.9167, "...": "..."},
    {
      "id": "escalera",
      "parcial": true,
      "horas_reglas": 0.0,
      "detalle": [],
      "sin_calcular": [{"regla_id": 1, "tarea": "soldadura", "tipo": "dato_faltante", "motivo": "falta el dato 'uniones' del ítem"}],
      "traslado_asignado": {"horas": 2.3333, "...": "..."}
    }
  ],
  "calculo": {
    "horas_reglas": 7.0,
    "horas_por_rol": {"oficial": 6.0, "peon": 1.0},
    "horas_min": 7.0,
    "horas_max": 7.0,
    "detalle": [{"regla_id": 2, "tarea": "traslado", "se_cuenta_por": "km", "cantidad": 10.0, "horas": 7.0, "...": "..."}],
    "sin_calcular": []
  },
  "horas_reglas": 10.0,
  "horas_por_rol": {"oficial": 9.0, "peon": 1.0},
  "horas_min": 10.0,
  "horas_max": 10.0,
  "parcial": true
}
```

- **Traslado una sola vez.** Las tareas por cálculo (rubro `traslado`, tarea `traslado` o que se cuentan por `km`) no se calculan por ítem: se calculan una vez, con la distancia del cálculo, y van en `calculo`. Las horas se reparten en partes iguales entre los ítems con `lleva_colocacion: true` a los que aplica la regla (3 h y 3 ítems → 1 h cada uno); ese reparto está en `items[].traslado_asignado` solo para que el backend lo guarde. **No se suma de nuevo:** el `traslado_asignado` de todos los ítems suma exactamente `calculo`. Los ítems sin `lleva_colocacion: true` no reciben traslado. Si ningún ítem lo recibe, o falta `distancia_km`, la tarea va una sola vez en `calculo.sin_calcular`.
- **Totales** (`horas_reglas`, `horas_por_rol`, `horas_min`, `horas_max`) = suma de las tareas propias de los ítems + `calculo`. `items[].horas_reglas` y `items[].detalle` no incluyen el traslado.
- **`parcial`.** Un ítem es `parcial` si alguna de sus tareas quedó sin calcular por dato faltante, ambigüedad o condición inválida (`sin_calcular`), o si falló el traslado que le toca; las reglas que no aplican (`no_aplica`) y las tareas `sin_regla` no lo marcan. El cálculo es `parcial` si algún ítem lo es o falla `calculo`. Cada ítem y `calculo` traen también `no_aplica`, y las filas de `detalle` la explicación de arriba. Un ítem con datos insuficientes no cambia el resultado de los demás.
- **Errores `422`:** `items` vacío, `id` faltante o repetido, campos fuera de rango, `regla_id` inexistente o inactiva, parámetros inválidos, y mezclar `items` con `tareas`, `item` o `margen_error_pct`. Sin token, `401`.

Para elegir el factor por ítem con reglas de la base, enviá `item.complejidad` con
`sencillo`, `intermedio` o `complejo`. El valor sale de la tabla `parametro` (`factor_complejidad_sencillo` 0,85, `factor_complejidad_intermedio` 1, `factor_complejidad_complejo` 1,3; iniciales, a validar con Delmonte). Otra complejidad, un factor ≤ 0 o una cantidad negativa responden `422`.
Si una tarea trae `factor_complejidad`, ese número se usa como factor base para esa tarea.
Las hojas con `item.caracteristicas.tipo_hoja` igual a `celosia` o `francesa`,
y los ítems con `item.tipo_trabajo: "alero"` e `item.caracteristicas.forma: "curvo"`,
multiplican el factor de las tareas de fabricación (rubro `taller`) por el parámetro
`factor_tipologia_compleja` de la tabla `parametro` (inicial 1.10, sujeto a validación con
el cliente). Los textos se comparan sin mayúsculas ni tildes. Pintura, colocación y traslado no
cambian, y un `factor_complejidad` explícito en la tarea no se multiplica. El parámetro solo
se lee si el ítem es de tipología compleja; si falta o es inválido, responde 422.

## Autenticación

Todo endpoint salvo `GET /api/v1/health` (y `/docs`, `/openapi.json`) exige `Authorization: Bearer <token>`: el mismo JWT de acceso que emite el backend (HS256, `tipo = "acceso"`; un refresh token no sirve). El Core lo valida con el mismo `JWT_SECRETO` que el backend y no consulta usuarios. Token ausente, inválido o vencido: `401`. Si `JWT_SECRETO` está vacío el servicio arranca, pero los endpoints protegidos responden `503` (`JWT_SECRETO sin configurar`). El backend tiene que reenviar el token del usuario al llamar a `/estimaciones`. En Swagger, botón Authorize.

## Estructura

Clean architecture: cada capa solo usa las que están más adentro, y `domain` no sabe nada de FastAPI ni de la base.

```
calculation-core/
├── app/
│   ├── main.py                  arranca FastAPI y registra los routers
│   ├── core/
│   │   └── config.py            configuración leída del .env (base, margen y JWT_SECRETO)
│   ├── domain/
│   │   ├── estimacion.py        fórmulas puras: reglas y margen
│   │   └── reglas.py            condición de la regla y Q (qué cuenta)
│   ├── application/
│   │   └── estimar.py           caso de uso: junta las fórmulas y arma el resultado
│   ├── infrastructure/
│   │   └── db/
│   │       └── session.py       conexión a PostgreSQL (solo lectura; las tablas y migraciones son del backend)
│   └── api/
│       ├── auth.py              requerir_token: valida el JWT del backend
│       └── v1/
│           ├── __init__.py      router /api/v1 (estimaciones protegidas con JWT)
│           ├── health.py        GET /health
│           ├── estimaciones.py  POST /estimaciones
│           └── schemas.py       lo que entra y sale de la API (Pydantic)
├── tests/
│   ├── test_estimacion.py       fórmulas del dominio y caso de uso
│   ├── test_reglas.py           condición y cantidad contada (Q)
│   └── test_api.py              endpoints (casos felices y 422)
├── .env.example                 variables de entorno; copiar a .env
├── Dockerfile                   imagen del servicio (puerto 8001)
├── package.json                 atajos npm que llaman a uv
├── pyproject.toml               dependencias y config de ruff y pytest
└── uv.lock                      versiones exactas de las dependencias
```

## Backend o módulo determinista: qué va en cada carpeta

**El backend administra los datos y el flujo; el módulo determinista solo calcula las horas.** El determinista no guarda nada: recibe datos, devuelve números y no recuerda nada entre un pedido y otro.

| Backend | Módulo determinista |
|---|---|
| Guarda y lee todo en PostgreSQL: cálculos, ítems, materiales, reglas, horas reales | No escribe en la base; como mucho lee reglas y parámetros |
| Altas, bajas y modificaciones de cálculos, materiales y reglas de tiempo | — |
| Usuarios, login, roles y permisos | — |
| El flujo: crear cálculo → cargar ítems → estimar → confirmar horas → realizar | — |
| Validaciones del flujo (no editar un cálculo enviado, no estimar sin ítems) | Validaciones del cálculo (cantidad negativa, factor ≤ 0) |
| Archivos en el bucket, reportes, Excel | — |
| Materiales y precios (Parte A) | — |
| Pedirle la estimación al módulo y guardar el resultado | Las fórmulas: horas por reglas `H = (T + Q·C)·F` |
| Registrar las horas reales al terminar la obra | — (el margen lo suma el backend) |
| Buscar trabajos para comparar, llamar al módulo de IA (k-NN) y avisar si no se usó | — |
| Mostrar la confianza al usuario | — |

### Reglas para los PR

1. **¿Cambia cómo se calculan las horas?** (una regla) → va en el **módulo determinista**. Si es del k-NN (obras parecidas, similitud, factor), es del **módulo de IA**.
2. **¿Cambia qué se guarda, quién puede hacer qué o en qué orden pasan las cosas?** → va en el **backend**.
3. **El backend no hace cuentas de horas.** Si un PR del backend tiene una fórmula de horas, se rechaza y se mueve al determinista.
4. **El determinista no escribe en la base ni conoce usuarios.** Las tablas y las migraciones de Alembic son solo del backend.
5. **El determinista es determinista:** con las mismas entradas devuelve siempre las mismas horas. Nada de fecha actual, azar ni llamadas a IA.
6. **Si un cambio toca las dos carpetas** (por ejemplo, un campo nuevo en `POST /api/v1/estimaciones`): primero se mergea el PR del determinista, después el del backend, y cada PR enlaza al otro.
7. **Cada regla nueva del determinista viene con su test** en `tests/test_estimacion.py`, con un ejemplo calculado a mano.

## Dónde va cada cosa

| Quiero agregar… | Va en |
|---|---|
| Una fórmula o regla nueva del cálculo | `app/domain/` (función pura, con su test en `tests/test_estimacion.py`) |
| Un paso que combina fórmulas o lee datos | `app/application/` |
| Una consulta a la base | `app/infrastructure/db/` (solo lectura) |
| Un endpoint | `app/api/v1/` y registrarlo en `app/api/v1/__init__.py` |
| Una variable de configuración | `app/core/config.py` y `.env.example` |

## Convenciones

Igual que el backend: código en español y `snake_case`; ramas `feat/…`, `fix/…`; Conventional Commits; PR con una aprobación. Nadie pushea a `main`.
