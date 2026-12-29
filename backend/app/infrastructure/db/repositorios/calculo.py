from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.infrastructure.db.models import Calculo, Item, Material


class CalculoRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener(self, calculo_id: int) -> Calculo | None:
        """El cálculo con sus ítems ya cargados (una sola consulta extra, no una por ítem)."""
        consulta = (
            select(Calculo)
            .options(selectinload(Calculo.items).selectinload(Item.materiales))
            .where(Calculo.id == calculo_id)
        )
        calculo = self.db.scalars(consulta).one_or_none()
        if calculo is not None:  # `Lleva` no tiene relación con Material: se adjunta a mano
            lleva = [m for i in calculo.items for m in i.materiales]
            ids = {m.material_id for m in lleva}
            consulta = select(Material).where(Material.id.in_(ids))
            por_id = {m.id: m for m in self.db.scalars(consulta)}
            for m in lleva:
                m.material = por_id[m.material_id]
        return calculo
