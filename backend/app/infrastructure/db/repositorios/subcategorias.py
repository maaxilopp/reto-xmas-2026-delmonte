from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Subcategoria, TipoTrabajo


class SubcategoriaRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def tipo_existe(self, tipo_id: int) -> bool:
        return self.db.get(TipoTrabajo, tipo_id) is not None

    def listar(self, tipo_id: int) -> list[Subcategoria]:
        q = (
            select(Subcategoria)
            .where(Subcategoria.tipo_trabajo_id == tipo_id, Subcategoria.activo)
            .order_by(Subcategoria.nombre)
        )
        return list(self.db.scalars(q))

    def obtener(self, tipo_id: int, id: int) -> Subcategoria | None:
        return self.db.scalar(
            select(Subcategoria).where(
                Subcategoria.id == id, Subcategoria.tipo_trabajo_id == tipo_id
            )
        )

    def obtener_por_nombre(self, tipo_id: int, nombre: str) -> Subcategoria | None:
        return self.db.scalar(
            select(Subcategoria).where(
                Subcategoria.tipo_trabajo_id == tipo_id,
                func.lower(Subcategoria.nombre) == nombre.lower(),
            )
        )

    def nueva(self, tipo_id: int, nombre: str) -> Subcategoria:
        sub = Subcategoria(tipo_trabajo_id=tipo_id, nombre=nombre, activo=True)
        self.db.add(sub)
        return sub

    def eliminar(self, sub: Subcategoria) -> None:
        self.db.delete(sub)

    def guardar(self) -> None:
        self.db.commit()
