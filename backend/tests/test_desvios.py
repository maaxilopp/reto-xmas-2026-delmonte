from decimal import Decimal

import pytest

from app.domain.desvios import calcular_desvio


def test_se_paso_de_las_horas():
    d = calcular_desvio(Decimal("20"), Decimal("25"))  # estimado 20 h, llevó 25 h
    assert d.desvio_horas == Decimal("5")
    assert d.desvio_pct == Decimal("25.00")


def test_sobraron_horas():
    d = calcular_desvio(Decimal("40"), Decimal("30"))
    assert d.desvio_horas == Decimal("-10")
    assert d.desvio_pct == Decimal("-25.00")


def test_sin_desvio():
    d = calcular_desvio(Decimal("12"), Decimal("12"))
    assert d.desvio_horas == 0
    assert d.desvio_pct == Decimal("0.00")


def test_sin_horas_estimadas_no_hay_porcentaje():
    d = calcular_desvio(Decimal("0"), Decimal("3"))
    assert d.desvio_horas == Decimal("3")
    assert d.desvio_pct is None


@pytest.mark.parametrize(
    "estimadas, reales, pct",
    [("3", "4", "33.33"), ("3", "5", "66.67"), ("8", "9", "12.50")],
)
def test_el_porcentaje_va_con_dos_decimales(estimadas, reales, pct):
    assert calcular_desvio(Decimal(estimadas), Decimal(reales)).desvio_pct == Decimal(pct)
