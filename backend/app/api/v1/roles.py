from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.roles import RolIn, RolOut
from app.application import roles
from app.infrastructure.db.repositorios.rol import RolRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/roles", tags=["roles"])


def _repo(db: Annotated[Session, Depends(get_db)]) -> RolRepositorio:
    return RolRepositorio(db)


Repo = Annotated[RolRepositorio, Depends(_repo)]


@router.get("", response_model=list[RolOut])
def listar(repo: Repo, incluir_inactivos: bool = False):
    return repo.listar(incluir_inactivos)


@router.get("/{id}", response_model=RolOut)
def obtener(id: IdPath, repo: Repo):
    with errores_http():
        return roles.obtener_rol(repo, id)


@router.post("", response_model=RolOut, status_code=201)
def crear(datos: RolIn, repo: Repo):
    with errores_http():
        return roles.crear_rol(repo, datos.nombre)


@router.put("/{id}", response_model=RolOut)
def modificar(id: IdPath, datos: RolIn, repo: Repo):
    with errores_http():
        return roles.modificar_rol(repo, id, datos.nombre)


@router.delete("/{id}", response_model=RolOut)
def desactivar(id: IdPath, repo: Repo):
    with errores_http():
        return roles.desactivar_rol(repo, id)
