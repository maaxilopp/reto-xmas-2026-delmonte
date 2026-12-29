from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.application.errores import Conflicto, NoEncontrado
from app.infrastructure.db.models import Material
from app.infrastructure.db.repositorios import materiales as repositorio


@dataclass(frozen=True)
class PaginaMateriales:
    items: list[Material]
    total: int
    page: int
    size: int


def consultar_catalogo(
    db: Session, familia: str | None, buscar: str | None, page: int, size: int
) -> PaginaMateriales:
    """Una página del catálogo de materiales activos, con filtro por familia y nombre."""
    items, total = repositorio.listar_materiales(db, familia, buscar, page, size)
    return PaginaMateriales(items=items, total=total, page=page, size=size)


def obtener_material(db: Session, id: int) -> Material:
    material = repositorio.obtener_material(db, id)
    if material is None:
        raise NoEncontrado(f"No existe el material {id}")
    return material


def _validar_nombre_libre(db: Session, nombre: str, id: int | None = None) -> None:
    if repositorio.existe_activo_con_nombre(db, nombre, id):
        raise Conflicto(f"Ya existe un material activo llamado '{nombre}'")


def crear_material(db: Session, datos: dict) -> Material:
    _validar_nombre_libre(db, datos["nombre"])
    material = Material(**datos, activo=True)
    db.add(material)
    db.commit()
    return material


def modificar_material(db: Session, id: int, datos: dict) -> Material:
    material = obtener_material(db, id)
    _validar_nombre_libre(db, datos["nombre"], id)
    for campo, valor in datos.items():
        setattr(material, campo, valor)
    db.commit()
    return material


def dar_de_baja_material(db: Session, id: int) -> Material:
    """Baja lógica: el material puede estar en ítems viejos, no se borra."""
    material = obtener_material(db, id)
    material.activo = False
    db.commit()
    return material
