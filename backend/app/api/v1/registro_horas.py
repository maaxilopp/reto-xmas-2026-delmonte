from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.v1.schemas.registro_horas import (
    RegistroHorasIn,
    RegistroHorasOut,
    RegistroHorasUpdate,
    RegistrosPaginadosOut,
)
from app.application.registro_horas import (
    actualizar_registro_horas,
    crear_registro_horas,
    eliminar_registro_horas,
    listar_registros_calculo,
    obtener_registro_horas,
)
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["registro-horas"])

IdPath = Annotated[int, Path(gt=0, le=2_147_483_647)]


@router.post(
    "/items/{item_id}/horas-reales",
    response_model=RegistroHorasOut,
    status_code=201,
)
def post_registro_horas(
    item_id: IdPath,
    data: RegistroHorasIn,
    db: Annotated[Session, Depends(get_db)],
) -> RegistroHorasOut:
    return crear_registro_horas(db, item_id, data)


@router.get(
    "/calculos/{calculo_id}/horas-reales",
    response_model=RegistrosPaginadosOut,
)
def get_registros_por_calculo(
    calculo_id: IdPath,
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RegistrosPaginadosOut:
    return listar_registros_calculo(db, calculo_id, page=page, size=size)


@router.get(
    "/items/{item_id}/horas-reales/{nro_registro}",
    response_model=RegistroHorasOut,
)
def get_registro_horas(
    item_id: IdPath,
    nro_registro: IdPath,
    db: Annotated[Session, Depends(get_db)],
) -> RegistroHorasOut:
    return obtener_registro_horas(db, item_id, nro_registro)


@router.put(
    "/items/{item_id}/horas-reales/{nro_registro}",
    response_model=RegistroHorasOut,
)
def put_registro_horas(
    item_id: IdPath,
    nro_registro: IdPath,
    data: RegistroHorasUpdate,
    db: Annotated[Session, Depends(get_db)],
) -> RegistroHorasOut:
    return actualizar_registro_horas(db, item_id, nro_registro, data)


@router.delete("/items/{item_id}/horas-reales/{nro_registro}", status_code=204)
def delete_registro_horas(
    item_id: IdPath,
    nro_registro: IdPath,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    eliminar_registro_horas(db, item_id, nro_registro)
    return Response(status_code=204)
