from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.dependencias import AdministradorActual
from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.usuarios import (
    UsuarioActivoIn,
    UsuarioConPasswordOut,
    UsuarioIn,
    UsuarioOut,
    UsuariosPaginaOut,
)
from app.application import usuarios
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/usuarios", tags=["usuarios"])
Db = Annotated[Session, Depends(get_db)]


def _respuesta_con_password(usuario, password_temporal: str) -> UsuarioConPasswordOut:
    datos_usuario = UsuarioOut.model_validate(usuario).model_dump()
    return UsuarioConPasswordOut(**datos_usuario, password_temporal=password_temporal)


@router.get("", response_model=UsuariosPaginaOut)
def listar(
    admin: AdministradorActual,
    db: Db,
    page: Annotated[int, Query(ge=1, le=2_147_483_647)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return usuarios.listar(db, page, size)


@router.post("", response_model=UsuarioConPasswordOut, status_code=201)
def crear(datos: UsuarioIn, admin: AdministradorActual, db: Db):
    with errores_http():
        usuario, password_temporal = usuarios.crear(db, datos.cedula, datos.nombre)
    return _respuesta_con_password(usuario, password_temporal)


@router.patch("/{id}", response_model=UsuarioOut)
def cambiar_estado(
    id: IdPath,
    datos: UsuarioActivoIn,
    admin: AdministradorActual,
    db: Db,
):
    with errores_http():
        return usuarios.cambiar_estado(db, id, datos.activo, admin.id)


@router.post("/{id}/nueva-password", response_model=UsuarioConPasswordOut)
def nueva_password(id: IdPath, admin: AdministradorActual, db: Db):
    with errores_http():
        usuario, password_temporal = usuarios.nueva_password(db, id)
    return _respuesta_con_password(usuario, password_temporal)
