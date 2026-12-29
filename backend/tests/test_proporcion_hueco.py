from decimal import Decimal

from app.domain.proporcion_hueco import PerfilParaHueco, calcular_proporcion_hueco

D = Decimal


def test_sin_perfiles_con_dato_no_hay_proporcion():
    assert calcular_proporcion_hueco([]) is None
    assert calcular_proporcion_hueco([PerfilParaHueco(D(2), "unidad", None)]) is None


def test_se_mide_en_metros_si_todos_tienen_largo():
    perfiles = [
        PerfilParaHueco(D(1), "barra", True, D(6)),  # 6 m hueco
        PerfilParaHueco(D(2), "m", False),  # 2 m macizo
        PerfilParaHueco(D(5), "unidad", None),  # chapa: sin dato, no cuenta
    ]
    assert calcular_proporcion_hueco(perfiles) == D("0.7500")


def test_sin_largo_se_mide_en_barras():
    perfiles = [PerfilParaHueco(D(1), "barra", True), PerfilParaHueco(D(3), "barra", False)]
    assert calcular_proporcion_hueco(perfiles) == D("0.2500")


def test_todo_hueco_es_uno_y_todo_macizo_es_cero():
    assert calcular_proporcion_hueco([PerfilParaHueco(D(2), "barra", True, D(6))]) == D("1")
    assert calcular_proporcion_hueco([PerfilParaHueco(D(2), "barra", False, D(6))]) == D("0")
