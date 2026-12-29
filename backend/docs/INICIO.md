# Cómo iniciar el backend

Guía para levantar el proyecto en Windows (PowerShell). En Linux o macOS los comandos son iguales (salvo `copy`, que es `cp`).

**Para levantar todo el sistema** (backend + módulo determinista + base) con un solo comando, seguí la sección *Cómo levantarlo* del [README](../README.md): desde la raíz del repositorio se corre `docker compose up -d --build`. Esta guía es para correr el backend local, fuera de Docker, mientras lo programás.

## Requisitos

| Herramienta | Versión | Para qué |
|---|---|---|
| Python | 3.12 o más nuevo (el proyecto usa 3.13) | Correr la API |
| uv | cualquiera reciente | Instalar las dependencias de Python (`uv.lock`) |
| Node.js | cualquiera reciente | Solo para los atajos `npm install` / `npm start` |
| Docker Desktop | cualquiera reciente | Levantar PostgreSQL 16 |
| Git | cualquiera | Clonar el repo |

Instalar uv (una sola vez, y después abrir una terminal nueva):

```powershell
winget install --id=astral-sh.uv -e
```

## Primera vez

```powershell
cd backend
copy .env.example .env
npm install
```

`npm install` llama a `uv sync`, que crea la carpeta `.venv` con Python y las dependencias exactas del `uv.lock`. El `.venv` es como `node_modules`: no hay que activarlo ni tocarlo nunca.

## Cada vez que trabajás

```powershell
npm run db        # PostgreSQL en localhost:5432 (Docker)
npm run migrate   # aplica migraciones (cuando haya)
npm start         # API en http://localhost:8000, se recarga sola al guardar
```

- Swagger: http://localhost:8000/api/v1/docs (publicado: https://delmonte.reto-ucu.net/api/v1/docs)
- Chequeo rápido: http://localhost:8000/api/v1/health → `{"status":"ok"}`
- Para cortar el servidor: `Ctrl+C`.

La API arranca aunque la base no esté levantada; la base solo hace falta para los endpoints que la usan y para las migraciones.

## Iniciar sesión

Casi todos los endpoints piden sesión. Cómo crear un usuario y entrar: [README](../README.md#iniciar-sesión).

## Todos los comandos

| npm | Qué hace por detrás |
|---|---|
| `npm install` | `uv sync` |
| `npm run up` | `docker compose up -d --build` (backend + determinista + base) |
| `npm run down` | `docker compose down` |
| `npm run logs` | `docker compose logs -f` |
| `npm start` | `uv run fastapi dev app/main.py` |
| `npm run db` | `docker compose up -d db` |
| `npm run usuario` | `docker compose exec api uv run --no-dev python -m app.crear_usuario` |
| `npm run migrate` | `uv run alembic upgrade head` |
| `npm test` | `uv run pytest` |
| `npm run lint` | `uv run ruff check . --fix` y `uv run ruff format .` |

npm es solo un atajo: el proyecto no tiene dependencias de Node. Si no tenés Node, corré directamente el comando de la derecha.

## Agregar dependencias

```powershell
uv add nombre-paquete            # dependencia de la app
uv add --dev nombre-paquete      # solo para desarrollo (tests, lint)
```

Commitear siempre `pyproject.toml` y `uv.lock` juntos. Nunca commitear `.venv` ni `.env`.

## Troubleshooting

### `No Python at '"C:\...\python.exe'`

El `.venv` quedó apuntando a un Python que ya no existe o que la terminal no encuentra (pasa si se creó con un Python que bajó uv y esa instalación falló). Solución: cerrar la terminal, abrir una nueva y rearmarlo con tu Python:

```powershell
Remove-Item -Recurse -Force .venv
uv sync --python C:\Python313\python.exe
```

Para saber dónde está tu Python: `where.exe python` o `py -0p`.

### `Remove-Item ... fastapi.exe ... está siendo utilizado en otro proceso`

Quedó un servidor corriendo (a veces el proceso que recarga el código sigue vivo aunque cerraste la terminal). Buscarlo y cerrarlo:

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='fastapi.exe'" | Select-Object ProcessId, CommandLine
Stop-Process -Id <ProcessId> -Force
```

Si no aparece, reiniciar la PC y volver a borrar `.venv`.

### `'uv' no se reconoce como un comando` al hacer `npm install` / `npm start`

uv no está instalado, o la terminal se abrió antes de instalarlo. Instalalo con winget (ver Requisitos) y abrí una terminal nueva. Si lo instalaste con `pip install --user uv`, no queda en el PATH: instalalo con winget.

### `No module named uv`

Mismo problema: uv se instaló con pip dentro de un Python y no como programa. Instalalo con winget y usá `uv` (o `npm ...`), no `python -m uv`.

### `npm.ps1 no se puede cargar porque la ejecución de scripts está deshabilitada`

PowerShell bloquea scripts por defecto. Habilitarlo solo para tu usuario:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### `Missing expected target directory for Python minor version link`

Error de uv al instalar un Python propio (por ejemplo, con antivirus). Usá el Python que ya tenés instalado: `uv sync --python C:\Python313\python.exe`.

### `[Errno 10048] ... address already in use` o el puerto 8000 está ocupado

Hay otro servidor en ese puerto. Cerralo, o usá otro: `uv run fastapi dev app/main.py --port 8001`.

### `unable to prepare context: path "../reto-xmas-2026-delmonte-..." not found`

`docker compose` no encuentra la carpeta de un servicio. Hay que correrlo desde la raíz del repositorio, donde está el `docker-compose.yml`.

### `Bind for 0.0.0.0:8000 failed: port is already allocated`

Tenés el mismo servicio corriendo dos veces: en Docker y con `npm start`. Apagá uno: `docker compose stop api` (o `determinista`) si vas a usar `npm start`, o cortá el `npm start` con `Ctrl+C`.

### El backend no llega al módulo determinista (`ConnectError` / `connection refused` en el puerto 8001)

El módulo no está levantado. `docker compose ps` tiene que mostrar `determinista` como `running`; si no, `docker compose up -d determinista`. Si el backend corre local, `MODULO_DETERMINISTA_URL` en `.env` tiene que ser `http://localhost:8001`.

### `connection refused` / `could not connect to server` al correr `npm run migrate` o endpoints con base

PostgreSQL no está levantado o el `.env` apunta a otro lado.

1. `docker compose ps`: el servicio `db` tiene que estar `running`. Si no: `npm run db`.
2. Si Docker dice que no puede conectarse, abrir Docker Desktop y esperar a que diga *Engine running*.
3. Revisar que `DATABASE_URL` en `.env` sea `postgresql+psycopg://delmonte:delmonte@localhost:5432/delmonte`.
4. Si ya tenés otro PostgreSQL instalado usando el puerto 5432, pararlo o cambiar el puerto en `docker-compose.yml` (por ejemplo `"5433:5432"`) y en `.env`.

### Cambié dependencias y algo no importa (`ModuleNotFoundError`)

Alguien agregó un paquete y no sincronizaste: `npm install` (o `uv sync`).
