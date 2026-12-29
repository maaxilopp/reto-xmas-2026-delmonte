from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.aprobacion import AprobacionOut, TransicionOut
from app.application.aprobar_calculo import aprobar_calculo
from app.application.iniciar_calculo import iniciar_calculo
from app.application.rechazar_calculo import rechazar_calculo
from app.infrastructure.db.repositorios.aprobacion import AprobacionRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["calculos"])


@router.post(
    "/calculos/{calculo_id}/aprobar",
    response_model=AprobacionOut,
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Sin estimación original, o en un estado que no se puede aprobar"},
    },
)
def aprobar(calculo_id: IdPath, db: Annotated[Session, Depends(get_db)]) -> AprobacionOut:
    with errores_http():  # NoEncontrado -> 404, Conflicto -> 409
        resultado = aprobar_calculo(calculo_id, AprobacionRepositorio(db))
        db.commit()  # un solo commit, al final
    return AprobacionOut(**vars(resultado))


@router.post(
    "/calculos/{calculo_id}/iniciar",
    response_model=TransicionOut,
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "El cálculo no está aprobado"},
    },
)
def iniciar(calculo_id: IdPath, db: Annotated[Session, Depends(get_db)]) -> TransicionOut:
    with errores_http():  # NoEncontrado -> 404, Conflicto -> 409
        estado = iniciar_calculo(calculo_id, AprobacionRepositorio(db))
        db.commit()
    return TransicionOut(calculo_id=calculo_id, estado=estado)


@router.post(
    "/calculos/{calculo_id}/rechazar",
    response_model=TransicionOut,
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Solo se rechazan cálculos en cotización o aprobados"},
    },
)
def rechazar(calculo_id: IdPath, db: Annotated[Session, Depends(get_db)]) -> TransicionOut:
    with errores_http():  # NoEncontrado -> 404, Conflicto -> 409
        estado = rechazar_calculo(calculo_id, AprobacionRepositorio(db))
        db.commit()
    return TransicionOut(calculo_id=calculo_id, estado=estado)
