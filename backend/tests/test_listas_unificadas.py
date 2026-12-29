"""Listas de valores unificadas con el equipo de IA (#41): sin base de datos."""

from decimal import Decimal

import pytest

from app.application.importar_historicos import _valor_caracteristica
from app.domain.derivados_item import ValorInvalidoError, validar_caracteristicas
from app.domain.valores import (
    CARACTERISTICAS_POR_TIPO,
    TERCERIZADO,
    TERMINACION,
    TIPO_CORDON,
)


def test_listas_del_issue():
    assert TIPO_CORDON == ("puntos", "cordon_continuo", "todo_el_contorno")
    assert TERMINACION == (
        "sin_terminacion",
        "antioxido",
        "antioxido_esmalte",
        "galvanizado_afuera",
    )
    assert len(TERCERIZADO) == 7 and "corte_perforado" in TERCERIZADO
    assert len(CARACTERISTICAS_POR_TIPO) == 16 and "cerramiento" not in CARACTERISTICAS_POR_TIPO


def test_cada_tipo_acepta_un_valor_valido_de_cada_pregunta():
    ejemplos = {int: 2, Decimal: 12.5, bool: True}
    for tipo, preguntas in CARACTERISTICAS_POR_TIPO.items():
        carac = {
            p: ejemplos.get(e, e[0] if isinstance(e, tuple) else None) for p, e in preguntas.items()
        }
        assert validar_caracteristicas(tipo, carac) == carac


@pytest.mark.parametrize("valor", [True, "12", -1, float("nan"), float("inf"), 10**9])
def test_decimal_invalido(valor):
    with pytest.raises(ValorInvalidoError):
        validar_caracteristicas("reja", {"separacion_cm": valor})


@pytest.mark.parametrize("valor", [1, 0, "si", "true", None])
def test_si_no_exige_booleano(valor):
    with pytest.raises(ValorInvalidoError):
        validar_caracteristicas("puerta", {"pano_fijo": valor})


def test_valores_del_csv_segun_la_pregunta():
    assert _valor_caracteristica(bool, "sí") is True
    assert _valor_caracteristica(bool, "no") is False
    assert _valor_caracteristica(Decimal, "12,5") == 12.5
    assert _valor_caracteristica(int, "3") == 3
    assert _valor_caracteristica(("a",), "a") == "a"
