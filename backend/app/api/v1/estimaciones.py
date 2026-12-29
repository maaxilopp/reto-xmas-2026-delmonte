from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from app.api.v1.schemas.estimaciones import GenerarResumenIn, ResumenEstimacionOut
from app.application.errores import Conflicto
from app.application.resumen_estimacion import (
    EstimacionNoEncontradaError,
    calcular_y_guardar_resumen_version,
)
from app.domain.resumen_estimacion import ErrorResumenEstimacion
from app.infrastructure.db.repositorios.resumen_estimacion_repositorio import (
    ResumenEstimacionRepositorio,
)
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/estimaciones", tags=["estimaciones"])
DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/{estimacion_id}/resumen",
    response_model=ResumenEstimacionOut,
    status_code=status.HTTP_200_OK,
)
def generar_resumen_estimacion(
    estimacion_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    db: DbSession,
    payload: GenerarResumenIn | None = None,
) -> ResumenEstimacionOut:
    repo = ResumenEstimacionRepositorio(db)
    cuerpo = payload or GenerarResumenIn()
    try:
        resumen = calcular_y_guardar_resumen_version(
            repo,
            estimacion_id=estimacion_id,
            confianza_ia=cuerpo.confianza_ia,
        )
    except EstimacionNoEncontradaError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Conflicto as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ErrorResumenEstimacion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ResumenEstimacionOut.model_validate(resumen)
