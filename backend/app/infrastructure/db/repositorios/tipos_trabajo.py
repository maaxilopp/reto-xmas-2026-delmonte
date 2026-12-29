from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Item, TipoTrabajo


class TipoTrabajoRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def listar(self, incluir_inactivos: bool = False) -> list[TipoTrabajo]:
        q = select(TipoTrabajo).order_by(TipoTrabajo.nombre)
        if not incluir_inactivos:
            q = q.where(TipoTrabajo.activo)
        return list(self.db.scalars(q))

    def obtener(self, id: int) -> TipoTrabajo | None:
        return self.db.get(TipoTrabajo, id)

    def obtener_por_nombre(self, nombre: str) -> TipoTrabajo | None:
        return self.db.scalar(select(TipoTrabajo).where(TipoTrabajo.nombre == nombre))

    def obtener_por_codigo(self, codigo: str) -> TipoTrabajo | None:
        return self.db.scalar(select(TipoTrabajo).where(TipoTrabajo.codigo == codigo))

    def en_uso(self, id: int) -> bool:
        return bool(self.db.scalar(select(exists().where(Item.tipo_trabajo_id == id))))

    def nuevo(self, codigo: str, nombre: str) -> TipoTrabajo:
        tipo = TipoTrabajo(codigo=codigo, nombre=nombre, activo=True)
        self.db.add(tipo)
        return tipo

    def eliminar(self, tipo: TipoTrabajo) -> None:
        self.db.delete(tipo)

    def guardar(self) -> None:
        self.db.commit()
