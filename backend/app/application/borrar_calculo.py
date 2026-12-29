"""Borrar un cálculo que todavía está en cotización, con todo lo que cuelga de él."""

import logging

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.application.errores import Conflicto, NoEncontrado
from app.domain.almacenamiento import AlmacenamientoArchivos
from app.infrastructure.db.models import (
    AjusteHoras,
    Archivo,
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Lleva,
    Procesamiento,
    Referencia,
    RegistroHoras,
)

logger = logging.getLogger(__name__)


def borrar_calculo(db: Session, calculo_id: int, almacenamiento: AlmacenamientoArchivos) -> None:
    """Las FK no tienen ON DELETE CASCADE: se borra en orden, hijos primero, y se confirma."""
    calculo = db.get(Calculo, calculo_id, with_for_update=True)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado != "en_cotizacion":
        raise Conflicto(
            f"Solo se puede borrar un cálculo en cotización; está en estado {calculo.estado}"
        )

    items = select(Item.id).where(Item.calculo_id == calculo_id)
    estimaciones = select(Estimacion.id).where(Estimacion.calculo_id == calculo_id)
    claves = list(db.scalars(select(Archivo.storage_key).where(Archivo.calculo_id == calculo_id)))

    db.execute(
        delete(Referencia).where(
            or_(
                Referencia.estimacion_id.in_(estimaciones),
                Referencia.item_id.in_(items),
                Referencia.item_historico_id.in_(items),
            )
        )
    )
    db.execute(delete(AjusteHoras).where(AjusteHoras.estimacion_id.in_(estimaciones)))
    db.execute(delete(DetalleEstimacion).where(DetalleEstimacion.estimacion_id.in_(estimaciones)))
    db.execute(delete(Estimacion).where(Estimacion.calculo_id == calculo_id))
    db.execute(delete(Lleva).where(Lleva.item_id.in_(items)))
    db.execute(delete(RegistroHoras).where(RegistroHoras.item_id.in_(items)))
    db.execute(delete(Procesamiento).where(Procesamiento.calculo_id == calculo_id))
    db.execute(delete(Archivo).where(Archivo.calculo_id == calculo_id))
    db.execute(delete(Item).where(Item.calculo_id == calculo_id))
    db.execute(delete(Calculo).where(Calculo.id == calculo_id))
    db.commit()

    # Recién con la base confirmada se borran los objetos: un fallo acá deja un huérfano, no un
    # archivo apuntado por una fila que ya no existe.
    for clave in claves:
        try:
            almacenamiento.eliminar(clave)
        except Exception:
            logger.exception("No se pudo borrar el objeto %s del cálculo %s", clave, calculo_id)
