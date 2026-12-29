from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas.tipos_trabajo import SubcategoriaIn, SubcategoriaOut
from app.application import subcategorias
from app.infrastructure.db.repositorios.subcategorias import SubcategoriaRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/tipos-trabajo/{tipo_id}/subcategorias", tags=["tipos-trabajo"])


def _repo(db: Annotated[Session, Depends(get_db)]) -> SubcategoriaRepositorio:
    return SubcategoriaRepositorio(db)


Repo = Annotated[SubcategoriaRepositorio, Depends(_repo)]
TipoId = Annotated[int, Path(gt=0, le=2_147_483_647)]
Id = Annotated[int, Path(gt=0, le=2_147_483_647)]


@router.get("", response_model=list[SubcategoriaOut])
def listar(tipo_id: TipoId, repo: Repo):
    with errores_http():
        return subcategorias.listar_subcategorias(repo, tipo_id)


@router.post("", response_model=SubcategoriaOut, status_code=201)
def crear(tipo_id: TipoId, datos: SubcategoriaIn, repo: Repo):
    with errores_http():
        return subcategorias.crear_subcategoria(repo, tipo_id, datos.nombre)


@router.delete("/{id}", status_code=204)
def eliminar(tipo_id: TipoId, id: Id, repo: Repo) -> None:
    with errores_http():
        subcategorias.eliminar_subcategoria(repo, tipo_id, id)
