from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.materiales import MaterialesOut, MaterialIn, MaterialOut
from app.application import materiales
from app.application.materiales import consultar_catalogo
from app.domain.valores import FAMILIA_MATERIAL
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["materiales"])

_FAMILIAS = "^(" + "|".join(FAMILIA_MATERIAL) + ")$"


@router.get("/materiales", response_model=MaterialesOut)
def listar(
    db: Annotated[Session, Depends(get_db)],
    familia: Annotated[str | None, Query(pattern=_FAMILIAS)] = None,
    buscar: Annotated[str | None, Query(max_length=120, pattern=r"^[^\x00]*$")] = None,
    page: Annotated[int, Query(ge=1, le=2_147_483_647)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MaterialesOut:
    pagina = consultar_catalogo(db, familia, buscar, page, size)
    return MaterialesOut.model_validate(pagina)


@router.get("/materiales/{id}", response_model=MaterialOut)
def obtener(id: IdPath, db: Annotated[Session, Depends(get_db)]):
    with errores_http():
        return materiales.obtener_material(db, id)


@router.post("/materiales", response_model=MaterialOut, status_code=201)
def crear(datos: MaterialIn, db: Annotated[Session, Depends(get_db)]):
    with errores_http():
        return materiales.crear_material(db, datos.model_dump())


@router.put("/materiales/{id}", response_model=MaterialOut)
def modificar(id: IdPath, datos: MaterialIn, db: Annotated[Session, Depends(get_db)]):
    with errores_http():
        return materiales.modificar_material(db, id, datos.model_dump())


@router.delete("/materiales/{id}", response_model=MaterialOut)
def dar_de_baja(id: IdPath, db: Annotated[Session, Depends(get_db)]):
    with errores_http():
        return materiales.dar_de_baja_material(db, id)
