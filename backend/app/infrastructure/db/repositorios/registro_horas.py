from datetime import date
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.infrastructure.db.models.calculo import Calculo, Item, RegistroHoras
from app.infrastructure.db.models.catalogo import Rol, Tarea


def obtener_item(db: Session, item_id: int, *, bloquear: bool = False) -> Item | None:
    # bloquear: serializa las altas del mismo ítem (nro_registro = max + 1).
    if bloquear:
        return db.scalar(select(Item).where(Item.id == item_id).with_for_update())
    return db.get(Item, item_id)


def obtener_rol(db: Session, rol_id: int) -> Rol | None:
    return db.get(Rol, rol_id)


def obtener_tarea(db: Session, tarea_id: int) -> Tarea | None:
    return db.get(Tarea, tarea_id)


def obtener_registro(db: Session, item_id: int, nro_registro: int) -> RegistroHoras | None:
    return db.get(RegistroHoras, {"item_id": item_id, "nro_registro": nro_registro})


def siguiente_nro_registro(db: Session, item_id: int) -> int:
    actual = db.scalar(
        select(func.max(RegistroHoras.nro_registro)).where(RegistroHoras.item_id == item_id)
    )
    return int(actual or 0) + 1


def crear_registro(
    db: Session,
    *,
    item_id: int,
    rol_id: int | None,
    tarea_id: int | None,
    horas: Decimal,
    fecha: date,
    fuente: str,
    es_medido: bool,
    notas: str | None,
) -> RegistroHoras:
    registro = RegistroHoras(
        item_id=item_id,
        nro_registro=siguiente_nro_registro(db, item_id),
        rol_id=rol_id,
        tarea_id=tarea_id,
        horas=horas,
        fecha=fecha,
        fuente=fuente,
        es_medido=es_medido,
        notas=notas,
    )
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


def listar_por_calculo(
    db: Session,
    *,
    calculo_id: int,
    page: int,
    size: int,
) -> tuple[list[RegistroHoras], int]:
    base: Select[tuple[RegistroHoras]] = (
        select(RegistroHoras)
        .join(Item, RegistroHoras.item_id == Item.id)
        .where(Item.calculo_id == calculo_id)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    stmt = (
        base.order_by(RegistroHoras.item_id.asc(), RegistroHoras.nro_registro.asc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return list(db.scalars(stmt).all()), int(total)


def calculo_existe(db: Session, calculo_id: int) -> bool:
    return db.get(Calculo, calculo_id) is not None


def guardar_registro(db: Session, registro: RegistroHoras) -> RegistroHoras:
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


def eliminar_registro(db: Session, registro: RegistroHoras) -> None:
    db.delete(registro)
    db.commit()
