from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.infrastructure.db.models import AjusteHoras, Calculo, Estimacion


class EstimacionRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def obtener_calculo(self, calculo_id: int) -> Calculo | None:
        # El bloqueo del cálculo serializa los ajustes concurrentes hasta el commit.
        return self.db.get(Calculo, calculo_id, with_for_update=True)

    def estimacion_vigente(self, calculo_id: int) -> Estimacion | None:
        """La original definitiva; si todavía no hay, la última original."""
        return self.db.scalar(
            select(Estimacion)
            .where(Estimacion.calculo_id == calculo_id, Estimacion.tipo == "original")
            .order_by(Estimacion.es_definitiva.desc(), Estimacion.id.desc())
            .limit(1)
            .options(selectinload(Estimacion.detalles))
        )

    def registrar_ajuste(
        self,
        estimacion_id: int,
        detalle_id: int | None,
        horas_anteriores: Decimal,
        horas_nuevas: Decimal,
        motivo: str,
    ) -> None:
        self.db.add(
            AjusteHoras(
                estimacion_id=estimacion_id,
                detalle_id=detalle_id,
                horas_anteriores=horas_anteriores,
                horas_nuevas=horas_nuevas,
                motivo=motivo,
            )
        )

    def guardar(self) -> None:
        self.db.commit()
