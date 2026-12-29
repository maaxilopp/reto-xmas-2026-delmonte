from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.infrastructure.db.models import Calculo, Estimacion, Item, Rol
from app.infrastructure.db.repositorios.calculos import obtener_ultima_estimacion


class CierreRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_calculo(self, calculo_id: int) -> Calculo | None:
        # El cálculo con sus ítems y horas reales. Lo bloquea: dos cierres a la vez no pisan
        consulta = (
            select(Calculo)
            .options(selectinload(Calculo.items).selectinload(Item.registros_horas))
            .where(Calculo.id == calculo_id)
            .with_for_update(of=Calculo)
        )
        return self.db.scalars(consulta).one_or_none()

    def estimacion_original(self, calculo_id: int) -> Estimacion | None:
        return obtener_ultima_estimacion(self.db, calculo_id)

    def nombres_de_roles(self) -> dict[int, str]:
        return {r.id: r.nombre for r in self.db.scalars(select(Rol))}
