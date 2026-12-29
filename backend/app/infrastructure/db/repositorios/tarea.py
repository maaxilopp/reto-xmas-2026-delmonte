from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Tarea


class TareaRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def listar(self, incluir_inactivas: bool = False, rubro: str | None = None) -> list[Tarea]:
        q = select(Tarea).order_by(Tarea.id)
        if not incluir_inactivas:
            q = q.where(Tarea.activa)
        if rubro is not None:
            q = q.where(Tarea.rubro == rubro)
        return list(self.db.scalars(q))

    def obtener(self, id: int) -> Tarea | None:
        return self.db.get(Tarea, id)

    def obtener_por_nombre(self, nombre: str) -> Tarea | None:
        return self.db.scalar(select(Tarea).where(Tarea.nombre == nombre))

    def nueva(self, nombre: str, rubro: str) -> Tarea:
        tarea = Tarea(nombre=nombre, rubro=rubro, activa=True)
        self.db.add(tarea)
        return tarea

    def guardar(self) -> None:
        self.db.commit()
