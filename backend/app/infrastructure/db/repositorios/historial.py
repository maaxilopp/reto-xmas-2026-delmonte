from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.application.aplicar_knn import Comparable
from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Material,
    RegistroHoras,
    Tarea,
)


class HistorialRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def comparables(self, tipo_trabajo_id: int, calculo_id: int) -> list[Comparable]:
        items = self.db.scalars(
            select(Item)
            .join(Calculo, Item.calculo_id == Calculo.id)
            .options(selectinload(Item.materiales))
            .where(
                Calculo.estado == "terminado",
                Calculo.id != calculo_id,
                Item.registro_completo.is_(True),
                Item.tipo_trabajo_id == tipo_trabajo_id,
            )
            .order_by(Item.id)
        ).all()
        if not items:
            return []
        lleva = [m for i in items for m in i.materiales]  # `Lleva` no trae el Material: a mano
        por_id = {
            m.id: m
            for m in self.db.scalars(
                select(Material).where(Material.id.in_({m.material_id for m in lleva}))
            )
        }
        for m in lleva:
            m.material = por_id[m.material_id]

        ids = [i.id for i in items]
        reales = dict(
            self.db.execute(
                select(RegistroHoras.item_id, func.sum(RegistroHoras.horas))
                .where(RegistroHoras.item_id.in_(ids))
                .group_by(RegistroHoras.item_id)
            ).all()
        )
        # La retroactiva más nueva de cada obra: las horas por reglas de hoy, sin margen.
        ultima = (
            select(func.max(Estimacion.id))
            .where(Estimacion.tipo == "retroactiva")
            .group_by(Estimacion.calculo_id)
        )
        con_retroactiva = set(
            self.db.scalars(
                select(Estimacion.calculo_id).where(
                    Estimacion.tipo == "retroactiva", Estimacion.id.in_(ultima)
                )
            )
        )
        reglas = dict(
            self.db.execute(
                select(DetalleEstimacion.item_id, func.sum(DetalleEstimacion.horas_reglas))
                .where(
                    DetalleEstimacion.estimacion_id.in_(ultima),
                    DetalleEstimacion.item_id.in_(ids),
                )
                .group_by(DetalleEstimacion.item_id)
            ).all()
        )
        # Por tarea (clave: Tarea.nombre; Tarea no tiene código). Si algún registro del ítem no
        # tiene tarea, el ítem va sin desglose: solo totales.
        reales_t = {
            (i, t): h
            for i, t, h in self.db.execute(
                select(RegistroHoras.item_id, Tarea.nombre, func.sum(RegistroHoras.horas))
                .join(Tarea, RegistroHoras.tarea_id == Tarea.id)
                .where(RegistroHoras.item_id.in_(ids))
                .group_by(RegistroHoras.item_id, Tarea.nombre)
            )
        }
        reglas_t = {
            (i, t): h
            for i, t, h in self.db.execute(
                select(
                    DetalleEstimacion.item_id,
                    Tarea.nombre,
                    func.sum(DetalleEstimacion.horas_reglas),
                )
                .join(Tarea, DetalleEstimacion.tarea_id == Tarea.id)
                .where(
                    DetalleEstimacion.estimacion_id.in_(ultima),
                    DetalleEstimacion.item_id.in_(ids),
                )
                .group_by(DetalleEstimacion.item_id, Tarea.nombre)
            )
        }
        # Estado de los registros por ítem: sin tarea (impide el desglose) y estimados a posteriori.
        sin_tarea, estimado = set(), set()
        for i, tarea_id, medido in self.db.execute(
            select(RegistroHoras.item_id, RegistroHoras.tarea_id, RegistroHoras.es_medido).where(
                RegistroHoras.item_id.in_(ids)
            )
        ):
            if tarea_id is None:
                sin_tarea.add(i)
            if not medido:
                estimado.add(i)
        por_tarea: dict[int, dict] = {}
        for (i, t), r in reales_t.items():
            if i in sin_tarea:  # ponytail: un registro sin tarea y no hay desglose confiable
                continue
            g = reglas_t.get((i, t), Decimal(0))
            if r > 0 and g > 0:
                por_tarea.setdefault(i, {})[t] = (r, g)
        return [
            Comparable(
                item=i,
                calculo_id=i.calculo_id,
                horas_reales=reales.get(i.id, Decimal(0)),
                horas_reglas=(
                    reglas.get(i.id, Decimal(0)) if i.calculo_id in con_retroactiva else None
                ),
                por_tarea=por_tarea.get(i.id, {}),
                es_medido=i.id not in estimado,
            )
            for i in items
        ]
