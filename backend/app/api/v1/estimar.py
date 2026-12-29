from decimal import Decimal
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.dependencias import token_de_acceso
from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.estimar import DetalleOut, EstimacionOut, HorasPorRolOut
from app.application.aplicar_knn import aplicar_knn
from app.application.estimacion_retroactiva import generar_retroactiva
from app.application.estimar_calculo import (
    ModuloCalculoCaido,
    RespuestaCoreInvalida,
    estimar_calculo,
)
from app.core.config import settings
from app.infrastructure.clientes.modulo_determinista import estimar as pedir_al_core
from app.infrastructure.clientes.modulo_ia import factor_analogia
from app.infrastructure.db.repositorios.calculo import CalculoRepositorio
from app.infrastructure.db.repositorios.catalogo import CatalogoRepositorio
from app.infrastructure.db.repositorios.estimacion import NuevaEstimacionRepositorio
from app.infrastructure.db.repositorios.historial import HistorialRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["estimaciones"])

MARGEN_POR_DEFECTO = "10"  # si no hay parámetro margen_error_pct en la base


def _armar_respuesta(estimacion, nombres_de_roles: dict[int, str]) -> EstimacionOut:
    """Las horas por rol se suman del detalle (no se guardan aparte)."""
    por_rol: dict[int, Decimal] = {}
    for d in estimacion.detalles:
        por_rol[d.rol_id] = por_rol.get(d.rol_id, Decimal(0)) + d.horas_sugeridas
    return EstimacionOut(
        id=estimacion.id,
        calculo_id=estimacion.calculo_id,
        tipo=estimacion.tipo,
        version_reglas=estimacion.version_reglas,
        metodo=estimacion.metodo,
        confianza=estimacion.confianza,
        margen_error_pct=estimacion.margen_error_pct,
        total_horas=estimacion.total_horas,
        horas_min=estimacion.horas_min,
        horas_max=estimacion.horas_max,
        aviso=estimacion.aviso,
        horas_por_rol=[
            HorasPorRolOut(rol_id=rol_id, rol=nombres_de_roles.get(rol_id, ""), horas=horas)
            for rol_id, horas in sorted(por_rol.items())
        ],
        detalles=[DetalleOut.model_validate(d, from_attributes=True) for d in estimacion.detalles],
        creado_en=estimacion.creado_en,
    )


@router.post(
    "/calculos/{calculo_id}/estimar",
    response_model=EstimacionOut,
    status_code=status.HTTP_201_CREATED,
)
def estimar(
    calculo_id: IdPath,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str, Depends(token_de_acceso)],
) -> EstimacionOut:
    catalogo = CatalogoRepositorio(db)
    margen = Decimal(catalogo.parametros().get("margen_error_pct", MARGEN_POR_DEFECTO))

    def core(payload: dict) -> dict:
        return pedir_al_core(payload, token)  # el Core exige el JWT del usuario

    knn = partial(
        aplicar_knn,
        ia=factor_analogia if settings.modulo_ia_url else None,  # sin URL: como si no respondiera
        historial=HistorialRepositorio(db),
        nombres_tarea=catalogo.nombres_de_tareas(),
        pedir_retroactiva=lambda id_obra: generar_retroactiva(db, id_obra, core),
    )
    try:
        with errores_http():
            estimacion = estimar_calculo(
                calculo_id,
                CalculoRepositorio(db),
                NuevaEstimacionRepositorio(db),
                core,
                catalogo,
                margen,
                knn=knn,
            )
        db.commit()  # un solo commit, al final: o se guarda todo o no se guarda nada
    except RespuestaCoreInvalida:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "El módulo determinista devolvió una respuesta inválida"
        ) from None
    except ModuloCalculoCaido:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "No se pudo calcular con el módulo determinista"
        ) from None
    return _armar_respuesta(estimacion, catalogo.nombres_de_roles())
