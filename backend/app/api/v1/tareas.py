from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.tareas import Rubro, TareaIn, TareaOut
from app.application import tareas
from app.domain.valores import RUBROS
from app.infrastructure.db.repositorios.tarea import TareaRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/tareas", tags=["tareas"])
router_rubros = APIRouter(prefix="/rubros", tags=["tareas"])


def _repo(db: Annotated[Session, Depends(get_db)]) -> TareaRepositorio:
    return TareaRepositorio(db)


Repo = Annotated[TareaRepositorio, Depends(_repo)]


@router_rubros.get("", response_model=list[str])
def listar_rubros():
    return list(RUBROS)


@router.get("", response_model=list[TareaOut])
def listar(repo: Repo, incluir_inactivas: bool = False, rubro: Rubro | None = None):
    return repo.listar(incluir_inactivas, rubro)


@router.get("/{id}", response_model=TareaOut)
def obtener(id: IdPath, repo: Repo):
    with errores_http():
        return tareas.obtener_tarea(repo, id)


@router.post("", response_model=TareaOut, status_code=201)
def crear(datos: TareaIn, repo: Repo):
    with errores_http():
        return tareas.crear_tarea(repo, datos.nombre, datos.rubro)


@router.put("/{id}", response_model=TareaOut)
def modificar(id: IdPath, datos: TareaIn, repo: Repo):
    with errores_http():
        return tareas.modificar_tarea(repo, id, datos.nombre, datos.rubro)


@router.delete("/{id}", response_model=TareaOut)
def desactivar(id: IdPath, repo: Repo):
    with errores_http():
        return tareas.desactivar_tarea(repo, id)
