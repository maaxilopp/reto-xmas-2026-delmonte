# Reto Xmas 2026 - Herrería Delmonte

Sistema experto que estima las horas de mano de obra de cada obra de una herrería, combinando reglas de tiempo con un algoritmo k-NN que aprende de las obras ya terminadas.

Proyecto del Reto Xmas de la Universidad Católica del Uruguay - Diciembre de 2026.

## Tecnologías

![Python](https://img.shields.io/badge/Python_3.13-FFD966?logo=python&logoColor=black)
![FastAPI](https://img.shields.io/badge/FastAPI-C1F0D0?logo=fastapi&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-B7E3FF?logo=postgresql&logoColor=black)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-FFC1DC?logo=sqlalchemy&logoColor=black)
![Alembic](https://img.shields.io/badge/Alembic-D9C8FF)
![Pydantic](https://img.shields.io/badge/Pydantic-FFD1B3?logo=pydantic&logoColor=black)
![MinIO](https://img.shields.io/badge/MinIO_(S3)-FFC1DC?logo=minio&logoColor=black)
![Docker](https://img.shields.io/badge/Docker_Compose-B7E3FF?logo=docker&logoColor=black)
![uv](https://img.shields.io/badge/uv-D9C8FF?logo=uv&logoColor=black)
![Pytest](https://img.shields.io/badge/pytest-FFD1B3?logo=pytest&logoColor=black)

## Descripción del proyecto

La herrería hace trabajos a medida (portones, rejas, escaleras, barandas, aleros) y el cuello de botella de su trabajo es el presupuesto: las horas de mano de obra de cada obra las estimaba el dueño por experiencia. El objetivo del sistema es estimarlas de forma **transparente**, explicando de dónde sale cada hora, para que esa tarea se pueda delegar en la persona que cotiza los materiales.

El sistema está dividido en tres servicios que se comunican por HTTP:

```
Front ──► Backend (:8000) ──► Módulo determinista (:8001): horas por reglas de tiempo
              ├──► Módulo de IA (:8002): corrección k-NN con obras parecidas
              ├──► PostgreSQL
              └──► Almacenamiento S3 (archivos adjuntos)
```

| Servicio                 | Carpeta               | Responsabilidad                                                                 |
| ------------------------ | --------------------- | ------------------------------------------------------------------------------- |
| **Backend**              | `backend/`            | Punto de entrada: usuarios, cálculos, ítems, materiales, reglas, flujo y base de datos |
| **Módulo determinista**  | `calculation-core/`   | Calcula las horas por reglas. No guarda nada: con las mismas entradas devuelve siempre lo mismo |
| **Módulo de IA**         | `ai-prediction-core/` | Devuelve un factor de corrección mirando cómo les fue a las reglas en obras parecidas |

El frontend no forma parte de este repositorio: consume la API del backend.

### Funcionalidades

- **Cálculos y sus ítems:** crear el cálculo de una obra y cargar cada trabajo con su tipo, medidas, cantidad y características (movimiento, tipo de hoja, proceso de soldadura, etc.).
- **Estimación por reglas:** cada tarea (corte, soldadura, pulido, pintura, herrajes, colocación, traslado) se calcula con la fórmula `H = (T + Q·C)·F`, separada por rol (oficial, medio oficial y peón), con un margen de error y la explicación de cada fila.
- **Corrección con k-NN:** si hay al menos 3 obras terminadas del mismo tipo, el módulo de IA ajusta las horas de las reglas con lo que pasó en las obras más parecidas, tarea por tarea. Si no hay con qué comparar, se queda con las reglas y avisa por qué.
- **Flujo de la cotización:** en cotización, aprobado, en curso, terminado o rechazado. Se puede ajustar a mano el total de horas dejando el motivo.
- **Horas reales:** al terminar la obra se registran las horas reales por tarea y rol, y se calcula el desvío contra lo estimado.
- **Registro por audio:** el navegador transcribe un audio del taller y el backend saca de ese texto las tareas, roles y horas, que se confirman en pantalla antes de guardarse.
- **Obras históricas:** importar obras anteriores y estimarlas con las reglas de hoy (estimación retroactiva), que es lo que usa el k-NN para comparar.
- **Catálogos:** materiales con precio y peso por metro, reglas de tiempo, tipos de trabajo, subcategorías, tareas y roles.
- **Archivos adjuntos:** planos, fotos y planillas de cada obra en un bucket S3, con links de descarga firmados.
- **Usuarios:** login con cédula y contraseña (JWT con refresh), administradores y cambio de contraseña.

### Implementación

- **Clean architecture** en los tres servicios: `domain` (reglas puras, sin base ni HTTP), `application` (casos de uso), `infrastructure` (base y clientes HTTP) y `api` (FastAPI). Las dependencias van siempre hacia adentro.
- **Reglas en la base:** los minutos de cada regla, las condiciones (`proceso_soldadura=mig`) y los parámetros (margen, factores de complejidad) se editan desde la API, sin tocar código. Cada estimación guarda la versión de las reglas con que se hizo.
- **k-NN explicable:** solo compara obras del mismo tipo de trabajo, con una distancia por atributos con pesos (medidas, peso, movimiento, tipo de hoja). El factor es igual a la mediana de horas reales ÷ horas por reglas de los 3 vecinos más parecidos, con topes entre 0,5 y 2 y una confianza según la cantidad de comparables. La respuesta incluye las obras de referencia usadas.
- **Seguridad:** el backend emite los JWT y el módulo determinista los valida con el mismo secreto. Contraseñas con Argon2.
- **Migraciones:** Alembic crea las tablas y carga los catálogos y reglas iniciales al levantar el sistema.

El contexto del cliente y las decisiones del módulo de IA están en [`ai-prediction-core/docs/CONTEXTO_PROYECTO.md`](ai-prediction-core/docs/CONTEXTO_PROYECTO.md), y los contratos entre servicios en [`backend/docs/`](backend/docs/).

## Estructura del repositorio

| Carpeta                         | Contenido                                                                          |
| ------------------------------- | ---------------------------------------------------------------------------------- |
| `backend/app/`                  | API principal: endpoints, casos de uso, modelos de la base y clientes de los módulos |
| `backend/alembic/`              | Migraciones de la base, con los catálogos y reglas iniciales                        |
| `backend/tests/`                | Tests del backend, incluidos flujos completos contra PostgreSQL                     |
| `backend/docs/`                 | Guía para desarrollar y contratos con el front y el módulo de IA                    |
| `calculation-core/app/`         | Fórmulas de las reglas de tiempo y endpoint `POST /api/v1/estimaciones`             |
| `ai-prediction-core/app/`       | k-NN, endpoint `POST /api/v1/factor-analogia` y lectura del historial               |
| `ai-prediction-core/app/evaluacion/` | Generador de historial ficticio y evaluación del error (leave-one-out)         |
| `ai-prediction-core/datos/`     | Historial ficticio y un pedido de ejemplo                                           |
| `docker-compose.yml`            | Levanta todo el sistema                                                             |

Cada servicio tiene su propio README con el detalle de su API.

## Cómo correrlo

Requisitos:

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) abierto.
- Opcional, para los atajos: [Node.js](https://nodejs.org/).
- Opcional, para correr los tests: Python 3.13 y [uv](https://docs.astral.sh/uv/).

### 1. Levantar todo

Desde la raíz del repositorio:

```bash
docker compose up -d --build
```

O con el atajo `npm run up`. La primera vez tarda unos minutos en construir las imágenes. Queda corriendo:

| Servicio            | URL                                 |
| ------------------- | ----------------------------------- |
| Backend (Swagger)   | http://localhost:8000/api/v1/docs   |
| Módulo determinista | http://localhost:8001/docs          |
| Módulo de IA        | http://localhost:8002/docs          |
| PostgreSQL          | `localhost:5432`, usuario, contraseña y base `delmonte` |
| Consola de archivos | http://localhost:9001, usuario y contraseña `minioadmin` |

Las migraciones se aplican solas al arrancar. Para verificar que todo está vivo, `/api/v1/health` en los puertos 8000, 8001 y 8002 tiene que devolver `{"status":"ok"}`.

Los valores por defecto son solo para desarrollo. Para cambiarlos (por ejemplo `JWT_SECRETO`), copiar `.env.example` a `.env`.

### 2. Cargar datos de ejemplo y crear un usuario

```bash
npm run demo      # 8 cálculos de ejemplo en distintos estados
npm run usuario   # pide cédula, nombre y contraseña
```

Sin Node: `docker compose exec api python -m app.datos_demo` y `docker compose exec api python -m app.crear_usuario`.

Los datos de ejemplo usan la cédula `12345672`. Para entrar con ella, correr `npm run usuario` con esa cédula y elegir una contraseña.

### 3. Probar la API

1. En http://localhost:8000/api/v1/docs, `POST /api/v1/auth/login` con `{"cedula": "...", "password": "..."}`.
2. Copiar el `access_token`, apretar **Authorize** y pegarlo.
3. Listar los cálculos con `GET /api/v1/calculos` y estimar uno con `POST /api/v1/calculos/{id}/estimar`.

El módulo de IA se puede probar solo: en http://localhost:8002/docs, `POST /api/v1/factor-analogia` con el contenido de `ai-prediction-core/datos/ejemplo_pedido.json`.

### 4. Apagar

```bash
docker compose down      # npm run down
docker compose down -v   # npm run reset: además borra la base y los archivos
```

### Tests

Cada servicio se testea desde su carpeta:

```bash
cd calculation-core   # o ai-prediction-core
uv sync
uv run pytest
```

El backend necesita además la clave de firma de archivos y, para los tests de integración, la base levantada (`docker compose up -d db`):

```bash
cd backend
uv sync
ALMACENAMIENTO_FIRMA_SECRETO=clave-solo-para-tests uv run pytest
```

En cada push, GitHub Actions corre Ruff y los tests de los tres servicios contra un PostgreSQL.

| Servicio              | Tests |
| --------------------- | ----- |
| `backend`             | 625   |
| `calculation-core`    | 234   |
| `ai-prediction-core`  | 57    |

### Evaluación del k-NN

```bash
cd ai-prediction-core
uv run python -m app.evaluacion.evaluar
```

Compara el error de las reglas solas, del factor del ítem y del factor por tarea sobre el historial ficticio, escondiendo cada obra y estimándola con las demás (leave-one-out).
