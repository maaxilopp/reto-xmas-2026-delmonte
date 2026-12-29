from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.application.errores import Conflicto, NoEncontrado
from app.application.finalizar_calculo import finalizar_calculo

OFICIAL, PEON = 1, 3


def _detalle(item_id, rol_id, sugeridas, ajustadas=None):
    return SimpleNamespace(
        item_id=item_id,
        rol_id=rol_id,
        horas_sugeridas=Decimal(sugeridas),
        horas_ajustadas=None if ajustadas is None else Decimal(ajustadas),
    )


def _registro(rol_id, horas):
    return SimpleNamespace(rol_id=rol_id, horas=Decimal(horas))


def _item(id, nro, registros):
    return SimpleNamespace(id=id, nro_item=nro, nombre=f"Ítem {nro}", registros_horas=registros)


class CierreFalso:
    def __init__(self, calculo, estimacion):
        self.calculo = calculo
        self.estimacion = estimacion

    def obtener_calculo(self, calculo_id):
        return self.calculo

    def estimacion_original(self, calculo_id):
        return self.estimacion


def _calculo(items, estado="en_curso"):
    return SimpleNamespace(id=1, estado=estado, items=items)


def _estimacion(detalles, total, ajustadas=None):
    return SimpleNamespace(
        id=9,
        detalles=detalles,
        total_horas=Decimal(total),
        horas_ajustadas=None if ajustadas is None else Decimal(ajustadas),
    )


def _caso_basico():
    """Ítem 10: estimado 20 h de oficial y llevó 25 h. Ítem 11: estimado 6 h de peón y llevó 4 h."""
    calculo = _calculo(
        [
            _item(10, 1, [_registro(OFICIAL, "15"), _registro(OFICIAL, "10")]),
            _item(11, 2, [_registro(PEON, "4")]),
        ]
    )
    estimacion = _estimacion([_detalle(10, OFICIAL, "20"), _detalle(11, PEON, "6")], "26")
    return calculo, CierreFalso(calculo, estimacion)


def test_finaliza_y_calcula_el_desvio_total():
    calculo, cierre = _caso_basico()
    resultado = finalizar_calculo(1, cierre)

    assert calculo.estado == "terminado"
    assert resultado.estado == "terminado"
    assert resultado.estimacion_id == 9
    assert resultado.total.horas_estimadas == Decimal("26")
    assert resultado.total.horas_reales == Decimal("29")
    assert resultado.total.desvio_horas == Decimal("3")
    assert resultado.total.desvio_pct == Decimal("11.54")


def test_desvio_por_item_y_rol():
    _, cierre = _caso_basico()
    primero, segundo = finalizar_calculo(1, cierre).items

    assert (primero.nro_item, primero.desvio.desvio_horas, primero.desvio.desvio_pct) == (
        1,
        Decimal("5"),
        Decimal("25.00"),
    )
    assert [(r.rol_id, r.desvio.desvio_horas) for r in primero.por_rol] == [(OFICIAL, Decimal("5"))]
    assert (segundo.nro_item, segundo.desvio.desvio_horas, segundo.desvio.desvio_pct) == (
        2,
        Decimal("-2"),
        Decimal("-33.33"),
    )


def test_horas_ajustadas_a_mano_reemplazan_a_las_sugeridas():
    calculo = _calculo([_item(10, 1, [_registro(OFICIAL, "30")])])
    estimacion = _estimacion([_detalle(10, OFICIAL, "20", ajustadas="24")], "20")
    item = finalizar_calculo(1, CierreFalso(calculo, estimacion)).items[0]
    assert item.desvio.horas_estimadas == Decimal("24")


def test_el_total_usa_el_ajuste_del_total_si_lo_hay():
    calculo = _calculo([_item(10, 1, [_registro(OFICIAL, "30")])])
    estimacion = _estimacion([_detalle(10, OFICIAL, "20")], "20", ajustadas="25")
    assert finalizar_calculo(1, CierreFalso(calculo, estimacion)).total.horas_estimadas == 25


def test_horas_sin_rol_van_aparte_y_al_final():
    calculo = _calculo([_item(10, 1, [_registro(None, "2"), _registro(OFICIAL, "5")])])
    estimacion = _estimacion([_detalle(10, OFICIAL, "4")], "4")
    por_rol = finalizar_calculo(1, CierreFalso(calculo, estimacion)).items[0].por_rol
    assert [r.rol_id for r in por_rol] == [OFICIAL, None]
    assert por_rol[1].desvio.horas_estimadas == 0
    assert por_rol[1].desvio.desvio_pct is None


def test_un_item_sin_horas_reales_tambien_aparece():
    calculo = _calculo([_item(10, 1, [_registro(OFICIAL, "5")]), _item(11, 2, [])])
    estimacion = _estimacion([_detalle(10, OFICIAL, "4"), _detalle(11, PEON, "6")], "10")
    vacio = finalizar_calculo(1, CierreFalso(calculo, estimacion)).items[1]
    assert (vacio.desvio.horas_estimadas, vacio.desvio.horas_reales) == (6, 0)


def test_calculo_inexistente():
    with pytest.raises(NoEncontrado):
        finalizar_calculo(1, CierreFalso(None, None))


def test_sin_horas_reales_no_finaliza():
    calculo = _calculo([_item(10, 1, [])])
    cierre = CierreFalso(calculo, _estimacion([_detalle(10, OFICIAL, "4")], "4"))
    with pytest.raises(Conflicto, match="horas reales"):
        finalizar_calculo(1, cierre)
    assert calculo.estado == "en_curso"


def test_calculo_sin_items_no_finaliza():
    with pytest.raises(Conflicto, match="horas reales"):
        finalizar_calculo(1, CierreFalso(_calculo([]), None))


@pytest.mark.parametrize("estado", ["terminado", "rechazado"])
def test_no_se_finaliza_dos_veces_ni_uno_rechazado(estado):
    calculo = _calculo([_item(10, 1, [_registro(OFICIAL, "5")])], estado=estado)
    with pytest.raises(Conflicto, match=estado):
        finalizar_calculo(1, CierreFalso(calculo, _estimacion([], "0")))
    assert calculo.estado == estado


def test_sin_estimacion_original_no_finaliza():
    calculo = _calculo([_item(10, 1, [_registro(OFICIAL, "5")])])
    with pytest.raises(Conflicto, match="estimación"):
        finalizar_calculo(1, CierreFalso(calculo, None))
    assert calculo.estado == "en_curso"
