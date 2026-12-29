from fastapi import APIRouter, Depends

from app.api.v1 import (
    adjuntos,
    aprobacion,
    archivos,
    auth,
    calculos,
    calculos_historicos,
    cierre,
    estimaciones,
    estimar,
    health,
    materiales,
    procesamientos,
    registro_horas,
    reglas_tiempo,
    roles,
    subcategorias,
    tareas,
    tipos_trabajo,
    usuarios,
)
from app.api.v1.dependencias import get_current_user

router = APIRouter(prefix="/api/v1")

# Públicos: health, login/refresh y la descarga con link firmado.
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(archivos.router_publico)

# Todo lo demás exige sesión: un router nuevo se agrega acá y queda protegido por defecto.
protegido = APIRouter(dependencies=[Depends(get_current_user)])
for r in (
    calculos.router,
    aprobacion.router,
    calculos_historicos.router,
    cierre.router,
    reglas_tiempo.router,
    archivos.router,
    adjuntos.router,
    registro_horas.router,
    procesamientos.router,
    estimaciones.router,
    estimar.router,
    roles.router,
    tareas.router,
    tareas.router_rubros,
    tipos_trabajo.router,
    subcategorias.router,
    materiales.router,
    usuarios.router,
):
    protegido.include_router(r)
router.include_router(protegido)
