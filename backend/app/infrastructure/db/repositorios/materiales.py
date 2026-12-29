from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Material


def _escapar_like(texto: str) -> str:
    """Para que `%` y `_` del usuario se busquen como texto y no como comodines."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def listar_materiales(
    db: Session, familia: str | None, buscar: str | None, page: int, size: int
) -> tuple[list[Material], int]:
    """Materiales activos, filtrados por familia y/o nombre, y el total sin paginar."""
    filtros = [Material.activo.is_(True)]
    if familia is not None:
        filtros.append(Material.familia == familia)
    buscar = buscar.strip() if buscar else None
    if buscar:
        filtros.append(Material.nombre.ilike(f"%{_escapar_like(buscar)}%", escape="\\"))

    total = db.scalar(select(func.count()).select_from(Material).where(*filtros)) or 0
    items = db.scalars(
        select(Material)
        .where(*filtros)
        .order_by(Material.familia, Material.nombre, Material.id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return list(items), total


def obtener_material(db: Session, id: int) -> Material | None:
    return db.get(Material, id)


def existe_activo_con_nombre(db: Session, nombre: str, excepto_id: int | None = None) -> bool:
    consulta = select(Material.id).where(Material.activo.is_(True), Material.nombre == nombre)
    if excepto_id is not None:
        consulta = consulta.where(Material.id != excepto_id)
    return db.scalar(consulta.limit(1)) is not None
