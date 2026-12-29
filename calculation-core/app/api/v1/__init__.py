from fastapi import APIRouter, Depends

from app.api.auth import requerir_token
from app.api.v1 import estimaciones, health

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(estimaciones.router, dependencies=[Depends(requerir_token)])
