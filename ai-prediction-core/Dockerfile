# Módulo de IA (k-NN, FastAPI + uv). Responde en el puerto 8002, como espera el docker-compose del backend.
# Dos etapas para que la imagen final sea chica y el cluster la baje rápido:
#   1) "build": uv instala las dependencias en /app/.venv
#   2) imagen final: solo Python, el .venv y el código (sin uv ni su caché)

# Base fijada por digest (Python 3.13.18), la MISMA en backend, calculation-core y ai-prediction-core:
# así el nodo guarda esa capa una sola vez para los tres. Para actualizarla, cambiar el digest en los tres repos.

# ---------- Etapa 1: dependencias ----------
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS build

# uv fijado por versión (no "latest") para que el build sea reproducible
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
# UV_NO_CACHE: no guardar la caché de descargas dentro de la imagen
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---------- Etapa 2: imagen final ----------
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# Parches de seguridad del sistema operativo (Trivy corta el build si quedan HIGH/CRITICAL)
# y sacar pip, que no se usa y trae librerías con CVEs
# Cambiar la fecha fuerza a rehacer esta capa: la caché del build guarda los paquetes viejos
ARG PARCHES_SO=2026-12-16
RUN echo "parches del SO: $PARCHES_SO" && apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && pip uninstall -y pip

ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

COPY --from=build /app/.venv /app/.venv
COPY app ./app

# No correr como root
RUN useradd --uid 10001 --no-create-home app
USER 10001

EXPOSE 8002
CMD ["fastapi", "run", "app/main.py", "--host", "0.0.0.0", "--port", "8002"]
