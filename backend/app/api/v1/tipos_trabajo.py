from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas.tipos_trabajo import (
    TipoTrabajoIn,
    TipoTrabajoModificarIn,
    TipoTrabajoOut,
)
from app.application import tipos_trabajo
from app.infrastructure.db.repositorios.tipos_trabajo import TipoTrabajoRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/tipos-trabajo", tags=["tipos-trabajo"])


def _repo(db: Annotated[Session, Depends(get_db)]) -> TipoTrabajoRepositorio:
    return TipoTrabajoRepositorio(db)


Repo = Annotated[TipoTrabajoRepositorio, Depends(_repo)]
Id = Annotated[int, Path(gt=0, le=2_147_483_647)]


@router.get("", response_model=list[TipoTrabajoOut])
def listar(repo: Repo, incluir_inactivos: bool = False):
    return repo.listar(incluir_inactivos)


@router.get("/{id}", response_model=TipoTrabajoOut)
def obtener(id: Id, repo: Repo):
    with errores_http():
        return tipos_trabajo.obtener_tipo(repo, id)


@router.post("", response_model=TipoTrabajoOut, status_code=201)
def crear(datos: TipoTrabajoIn, repo: Repo):
    with errores_http():
        return tipos_trabajo.crear_tipo(repo, datos.codigo, datos.nombre)


@router.put("/{id}", response_model=TipoTrabajoOut)
def modificar(id: Id, datos: TipoTrabajoModificarIn, repo: Repo):
    with errores_http():
        return tipos_trabajo.modificar_tipo(repo, id, datos.nombre, datos.activo)


@router.post("/{id}/desactivar", response_model=TipoTrabajoOut)
def desactivar(id: Id, repo: Repo):
    with errores_http():
        return tipos_trabajo.desactivar_tipo(repo, id)


@router.delete("/{id}", status_code=204, responses={409: {"description": "Usado en cálculos"}})
def eliminar(id: Id, repo: Repo) -> None:
    with errores_http():
        tipos_trabajo.eliminar_tipo(repo, id)
