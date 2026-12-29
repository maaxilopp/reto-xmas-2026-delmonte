# Delmonte: backend

API en FastAPI del sistema que estima las horas-persona de mano de obra de cada obra de la herrería Delmonte. Es el punto de entrada del front: guarda los datos en PostgreSQL y los archivos en un bucket, y le pide las estimaciones a los módulos de cálculo.

```
Front ──► Back (esta carpeta) ──► Módulo determinista  (`calculation-core/`): horas por reglas
              ├──► Módulo de IA  (`ai-prediction-core/`): k-NN, opcional
              ├──► PostgreSQL
              └──► Bucket (archivos)
```

## Cómo levantarlo

El sistema son tres servicios (backend, módulo determinista y módulo de IA) más la base y el almacenamiento. Se levantan **todos juntos** con Docker desde la raíz del repositorio (ver el [README principal](../README.md)).

### 1. Levantar todo

Con Docker Desktop abierto (que diga *Engine running*):

```powershell
# desde la raíz del repositorio
docker compose up -d --build
```

O con el atajo `npm run up`. Eso deja corriendo:

| Servicio | URL | Carpeta |
|---|---|---|
| Backend | http://localhost:8000/api/v1/docs | `backend/` |
| Módulo determinista | http://localhost:8001/docs | `calculation-core/` |
| Módulo de IA (k-NN) | http://localhost:8002/docs | `ai-prediction-core/` |
| PostgreSQL | localhost:5432 (usuario, clave y base: `delmonte`) | imagen oficial |
| API S3 local (compatible con MinIO) | http://localhost:9000 | almacenamiento Silo |
| Consola Silo | http://localhost:9001 | almacenamiento Silo |

El backend usa MinIO como proveedor S3. Para el almacenamiento local, Compose levanta Silo,
un fork mantenido y compatible con S3 de MinIO, porque las imágenes oficiales de MinIO ya no
se pueden descargar de Docker Hub. Compose crea el bucket `delmonte` al levantar los servicios
y conserva los objetos en el volumen `minio_data`. Para revisar un adjunto, abrí
[la consola de Silo](http://localhost:9001), iniciá sesión con `minioadmin` / `minioadmin`
(valores de desarrollo que podés cambiar en `.env` con `AWS_ACCESS_KEY_ID` y
`AWS_SECRET_ACCESS_KEY`) y entrá al bucket `delmonte`. Subí un
adjunto desde Swagger (`/api/v1/docs`) y actualizá la vista del bucket para verlo.

Para verificar que los dos están vivos: `/api/v1/health` en cada puerto tiene que devolver `{"status":"ok"}`.

La migración inicial se ejecuta automáticamente antes de arrancar el backend. Crea el catálogo de
tareas, las reglas de tiempo iniciales y los parámetros globales. Los tiempos de ejemplo están
marcados como **a validar**; se deben ajustar cuando se releven los datos reales.

Las reglas se listan en `GET /api/v1/reglas-tiempo`, se crean en `POST /api/v1/reglas-tiempo`
y se modifican o activan/desactivan en `PATCH /api/v1/reglas-tiempo/{id}`. Usan los nombres de la
tabla: `se_cuenta_por`, `preparacion_min`, `min_oficial`, `min_medio_oficial` y `min_peon`.
`PATCH` cambia solo los campos que se mandan.

- `se_cuenta_por`: qué dato del ítem cuenta la regla. Tiene que ser uno que el determinista sepa
  leer (`uniones`, `n_cortes`, `metros_soldadura`, `superficie_m2`, `km`, etc.).
- `condicion`: formato `campo=valor; campo2=valor1|valor2` (por ejemplo
  `proceso_soldadura=mig`). Vacía o `null` significa que la regla se aplica siempre. El endpoint
  responde 422 si el texto no cumple el formato.

Ejemplo:

```json
{
  "tarea_id": 1,
  "se_cuenta_por": "n_cortes",
  "condicion": null,
  "preparacion_min": 10,
  "min_oficial": 3
}
```

La migración también carga los parámetros iniciales (`margen_error_pct`, `horas_por_jornal`,
`curva_aprendizaje` y los factores de complejidad). Salen de
`catalogos/parametros.csv` del equipo de IA.

| Para… | Comando | Atajo |
|---|---|---|
| Ver si están corriendo | `docker compose ps` | |
| Ver los logs | `docker compose logs -f` | `npm run logs` |
| Cargar cálculos de ejemplo | `docker compose exec api uv run --no-dev python -m app.datos_demo` | `npm run demo` |
| Apagar todo | `docker compose down` | `npm run down` |
| Reconstruir después de un cambio | `docker compose up -d --build` | `npm run up` |

### 2. Trabajar en un servicio con recarga automática

Los contenedores no se recargan solos al guardar. Para programar en uno, se apaga ese contenedor y se corre local; los demás siguen en Docker y se ven en los mismos puertos:

```powershell
docker compose stop api      # o determinista, el que vayas a tocar
npm install                  # solo la primera vez (en la carpeta de ese servicio)
npm start                    # se recarga solo al guardar
```

Para volver a Docker: `Ctrl+C` y `docker compose up -d api`.

Requiere Docker Desktop y Git; para correr un servicio local, además Python 3.12+, [uv](https://docs.astral.sh/uv/) y Node.js. Guía completa y solución de problemas: [docs/INICIO.md](docs/INICIO.md).

## Iniciar sesión

Todos los endpoints piden sesión, salvo `/api/v1/health`, `/api/v1/auth/login`, `/api/v1/auth/refresh` y las descargas con link firmado.

1. Crear un usuario: `npm run usuario` (equivale a `docker compose exec api uv run --no-dev python -m app.crear_usuario`). Pide cédula, nombre y contraseña; si la cédula ya existe, cambia la contraseña.
2. `POST /api/v1/auth/login` con `{"cedula": "...", "password": "..."}` devuelve `access_token` y `refresh_token`.
3. En Swagger (`/api/v1/docs`), botón **Authorize**, pegar el `access_token`. El resto de las llamadas van con `Authorization: Bearer <access_token>`.
4. `JWT_SECRETO`: si está vacío se genera uno en cada arranque y todos tienen que volver a entrar. En el servidor hay que definirlo (32 caracteres o más). **Para estimar (`POST /calculos/{id}/estimar`) tiene que estar definido**: el backend le reenvía al módulo determinista el token del usuario y ese módulo lo valida con el mismo `JWT_SECRETO` (el `docker-compose.yml` se lo pasa a los dos). Con el secreto vacío cada servicio genera uno distinto y el módulo rechaza el token.
5. Si tu base local tenía usuarios con mail, la migración avisa. Si es de prueba, borrala con `docker compose down -v` y volvé a levantar.

Los datos de ejemplo (`npm run demo`) usan la cédula 12345672, sin contraseña hasta que le pongas una con `npm run usuario`.

## Estructura

El código sigue *clean architecture*: está separado en capas y cada capa solo puede usar las que están más adentro. El centro (`domain`) no sabe nada de FastAPI ni de la base; así se puede testear sin levantar nada.

```
backend/
├── app/                         código de la API
│   ├── main.py                  arranca FastAPI y registra los routers
│   ├── core/
│   │   └── config.py            configuración leída del .env (URL de la base, jornada, URLs de los módulos)
│   ├── domain/                  reglas de negocio puras, sin base ni HTTP (el cálculo de horas no: es del módulo)
│   ├── application/             casos de uso: "crear cálculo", "estimar", "registrar horas reales"
│   ├── infrastructure/          todo lo que habla con el exterior
│   │   ├── clientes/
│   │   │   └── modulo_determinista.py   llama a POST /api/v1/estimaciones del módulo determinista
│   │   └── db/
│   │       ├── base.py          clase Base de la que heredan los modelos SQLAlchemy
│   │       └── session.py       conexión a PostgreSQL y get_db() para los endpoints
│   └── api/                     capa HTTP
│       └── v1/
│           ├── __init__.py      router /api/v1 que junta todos los endpoints
│           └── health.py        GET /api/v1/health
├── alembic/                     migraciones de la base
│   ├── env.py                   conecta Alembic con la config y los modelos
│   └── versions/                una migración por cada cambio de tablas
├── tests/                       pytest; un archivo por módulo (test_<modulo>.py)
├── docs/
│   └── INICIO.md                cómo levantar el proyecto y troubleshooting
├── .env.example                 variables de entorno; copiar a .env (el .env no se commitea)
├── Dockerfile                   imagen de la API
├── package.json                 atajos npm (npm start, npm test...) que llaman a uv
├── pyproject.toml               dependencias de Python y config de ruff y pytest
├── uv.lock                      versiones exactas de las dependencias (se commitea)
├── alembic.ini                  config de Alembic
└── .python-version              versión de Python del proyecto
```

Las dependencias van siempre hacia adentro:

```
api ──► application ──► domain
infrastructure ──► application
```

`domain` no importa nada del resto. `api` no tiene lógica de negocio: recibe el request, llama a un caso de uso y devuelve la respuesta.

## Backend o módulo determinista: qué va en cada carpeta

**El k-NN no es nuestro:** lo hace el equipo de IA. El backend primero estima con las reglas del determinista y después, si hay al menos N trabajos realizados del mismo tipo para comparar, le pide a la IA una estimación más precisa. Si no hay con qué comparar o la IA no responde, se queda con las reglas y avisa por qué no se usó el k-NN (ver #16 y #28).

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
| Registrar las horas reales al terminar la obra | El margen sobre las horas |
| Buscar trabajos para comparar, llamar al módulo de IA (k-NN) y avisar si no se usó | — |
| Mostrar la confianza al usuario | — |

### Reglas para los PR

1. **¿Cambia cómo se calculan las horas?** (una regla, el margen) → va en el **módulo determinista**. Si es del k-NN (obras parecidas, similitud, factor), es del **módulo de IA**.
2. **¿Cambia qué se guarda, quién puede hacer qué o en qué orden pasan las cosas?** → va en el **backend**.
3. **El backend no hace cuentas de horas.** Si un PR del backend tiene una fórmula de horas, se rechaza y se mueve al determinista.
4. **El determinista no escribe en la base ni conoce usuarios.** Las tablas y las migraciones de Alembic son solo del backend.
5. **El determinista es determinista:** con las mismas entradas devuelve siempre las mismas horas. Nada de fecha actual, azar ni llamadas a IA.
6. **Si un cambio toca las dos carpetas** (por ejemplo, un campo nuevo en `POST /api/v1/estimaciones`): primero se mergea el PR del determinista, después el del backend, y cada PR enlaza al otro.
7. **Cada regla nueva del determinista viene con su test** en `tests/test_estimacion.py`, con un ejemplo calculado a mano.

## Dónde va cada cosa

| Quiero agregar… | Va en | Ejemplo |
|---|---|---|
| Un endpoint nuevo | `app/api/v1/<recurso>.py` y registrarlo en `app/api/v1/__init__.py` | `calculos.py` con `GET /calculos` |
| Lo que recibe o devuelve un endpoint | `app/api/v1/schemas/` (Pydantic, `XxxIn` / `XxxOut`) | `CalculoIn`, `CalculoOut` |
| Un paso del flujo que junta varias cosas | `app/application/` | `estimar_calculo()`: lee el cálculo, llama al módulo, guarda las horas |
| Una regla o cuenta del negocio | `app/domain/` (función pura, sin base). Las fórmulas de horas van en el módulo determinista | conversión de horas a jornales |
| Una tabla | `app/infrastructure/db/models/` y después `uv run alembic revision --autogenerate -m "..."` | `class Calculo(Base)` |
| Consultas a la base | `app/infrastructure/db/repositorios/` | `CalculoRepositorio.obtener(id)` |
| Llamar a otro servicio (módulos, bucket) | `app/infrastructure/clientes/` | `modulo_determinista.py` |
| Una variable de configuración | `app/core/config.py` y `.env.example` | `MODULO_DETERMINISTA_URL` |
| Un test | `tests/test_<modulo>.py` | `test_calculos.py` |

Las carpetas que todavía no existen se crean cuando haga falta la primera pieza.

## Convenciones

- Código, tablas y endpoints en español y `snake_case`; rutas en plural con guiones (`/reglas-tiempo`), prefijo `/api/v1`.
- Plata en `Decimal` / `NUMERIC(14,2)`, nunca `float`.
- Ramas `feat/<issue>-desc`, `fix/…`, `docs/…`; commits con Conventional Commits (`feat(calculos): …`); PR con una aprobación. Nadie pushea a `main`.
