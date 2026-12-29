from fastapi import FastAPI

from app.api.v1 import router as api_v1
from app.core.config import settings

# Swagger bajo /api/v1: en el cluster solo /api llega al backend (el resto del host es del front).
app = FastAPI(
    title=settings.app_name,
    docs_url="/api/v1/docs",
    redoc_url=None,
    openapi_url="/api/v1/openapi.json",
)
app.include_router(api_v1)
