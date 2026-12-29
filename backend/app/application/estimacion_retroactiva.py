"""Estimación retroactiva (#24): un cálculo terminado estimado con las reglas de hoy."""

import logging
from collections.abc import Callable
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.errores import Conflicto
from app.application.estimar_calculo import ModuloCalculoCaido, estimar_calculo
from app.infrastructure.db.repositorios.calculo import CalculoRepositorio
from app.infrastructure.db.repositorios.catalogo import CatalogoRepositorio
from app.infrastructure.db.repositorios.estimacion import NuevaEstimacionRepositorio

logger = logging.getLogger(__name__)


def generar_retroactiva(db: Session, calculo_id: int, core: Callable[[dict], dict]) -> int | None:
    """Pide y guarda la retroactiva. Devuelve su id, o None si quedó pendiente.

    Nunca lanza por el Core o por falta de detalle: el llamador ya confirmó lo suyo
    (la carga o el cierre) y solo se revierte la estimación.
    """
    try:
        estimacion = estimar_calculo(
            calculo_id,
            CalculoRepositorio(db),
            NuevaEstimacionRepositorio(db),
            core,
            CatalogoRepositorio(db),
            Decimal(0),  # el historial de k-NN usa horas por reglas sin margen
            tipo="retroactiva",
        )
        estimacion_id = estimacion.id
        db.commit()
    except (ModuloCalculoCaido, Conflicto) as error:
        db.rollback()
        logger.warning(
            "Retroactiva pendiente para cálculo %s (%s)", calculo_id, type(error).__name__
        )
        return None
    return estimacion_id
