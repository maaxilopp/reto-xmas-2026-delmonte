from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Calculo, Estimacion


class AprobacionRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_calculo(self, calculo_id: int) -> Calculo | None:
        # Lo bloquea: dos aprobaciones a la vez no se pisan.
        return self.db.get(Calculo, calculo_id, with_for_update=True)

    def originales(self, calculo_id: int) -> list[Estimacion]:
        consulta = (
            select(Estimacion)
            .where(Estimacion.calculo_id == calculo_id, Estimacion.tipo == "original")
            .order_by(Estimacion.id)
        )
        return list(self.db.scalars(consulta))

    def flush(self) -> None:
        self.db.flush()
