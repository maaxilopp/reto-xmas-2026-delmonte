from collections.abc import Iterable
from decimal import Decimal


def jornales_a_horas(jornales: Decimal, horas_por_jornada: int) -> Decimal:
    """Convierte jornales a horas. 1 jornal = horas_por_jornada horas (Delmonte: 9)."""
    return jornales * Decimal(horas_por_jornada)


def sumar(horas: Iterable[Decimal]) -> Decimal | None:
    """Suma de horas, o None si no hay ninguna: "sin datos" no es lo mismo que 0 h."""
    valores = list(horas)
    return sum(valores, Decimal(0)) if valores else None
