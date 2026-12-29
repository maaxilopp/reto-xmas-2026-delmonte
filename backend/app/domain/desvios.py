"""Desvío entre las horas estimadas y las horas reales."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

_DOS_DECIMALES = Decimal("0.01")


@dataclass(frozen=True)
class Desvio:
    horas_estimadas: Decimal
    horas_reales: Decimal
    desvio_horas: Decimal  # reales - estimadas: positivo = se pasó, negativo = sobraron horas
    desvio_pct: Decimal | None  # None si no había horas estimadas (no se puede dividir por 0)


def calcular_desvio(horas_estimadas: Decimal, horas_reales: Decimal) -> Desvio:
    """Ej.: estimado 20 h, llevó 25 h -> desvío de 5 h, es decir 25 %."""
    horas = horas_reales - horas_estimadas
    if horas_estimadas == 0:
        porcentaje = None
    else:
        porcentaje = (horas / horas_estimadas * 100).quantize(_DOS_DECIMALES, ROUND_HALF_UP)
    return Desvio(horas_estimadas, horas_reales, horas, porcentaje)
