"""Tests del factor por tarea, con el factor del ítem como respaldo."""

from app.domain.knn import estimar_factor
from app.evaluacion.evaluar import evaluar_loo
from app.evaluacion.sinteticos import generar_historial


def _item(id_):
    return {"id": id_, "tipo_trabajo": "porton", "peso_kg": 100.0, "ancho_m": 3.0, "alto_m": 2.0}


def _vecino(id_, por_tarea=None, **flags):
    por_tarea = por_tarea or {}
    entrada = {
        "item": _item(id_),
        "horas_reales": sum(h["horas_reales"] for h in por_tarea.values()) or 15.0,
        "horas_reglas": sum(h["horas_reglas"] for h in por_tarea.values()) or 10.0,
        **flags,
    }
    if por_tarea:
        entrada["por_tarea"] = por_tarea
    return entrada


# El ejemplo de la charla: las reglas aciertan en corte y pintura, y en soldadura se
# quedan cortas a la mitad. Total: 10 h de reglas, 15 h reales.
EJEMPLO = {
    "corte": {"horas_reales": 2.0, "horas_reglas": 2.0},
    "pintura": {"horas_reales": 3.0, "horas_reglas": 3.0},
    "armado_soldadura": {"horas_reales": 10.0, "horas_reglas": 5.0},
}


def test_cada_tarea_se_corrige_por_su_cuenta():
    r = estimar_factor(_item(99), [_vecino(i, EJEMPLO) for i in (1, 2, 3)])
    assert r["factor_analogia"] == 1.5  # el ítem completo
    f = r["factores_por_tarea"]
    assert f["corte"]["factor_analogia"] == 1.0  # estaba bien: no se toca
    assert f["pintura"]["factor_analogia"] == 1.0
    assert f["armado_soldadura"]["factor_analogia"] == 2.0  # la que fallaba


def test_sin_horas_por_tarea_solo_hay_factor_del_item():
    r = estimar_factor(_item(99), [_vecino(i) for i in (1, 2, 3)])
    assert r["usa_knn"]
    assert r["factores_por_tarea"] == {}


def test_tarea_con_pocos_vecinos_usa_el_factor_del_item():
    solo_soldadura = {"armado_soldadura": EJEMPLO["armado_soldadura"]}
    con_pintura = {**solo_soldadura, "pintura": EJEMPLO["pintura"]}
    hist = [_vecino(1, con_pintura), _vecino(2, con_pintura), _vecino(3, solo_soldadura)]
    f = estimar_factor(_item(99), hist)["factores_por_tarea"]
    assert "armado_soldadura" in f  # 3 vecinos la registraron
    assert "pintura" not in f  # solo 2: respaldo con el factor del ítem


def test_registro_incompleto_sirve_para_sus_tareas_pero_no_para_el_total():
    hist = [_vecino(i, EJEMPLO, registro_completo=False) for i in (1, 2, 3)]
    r = estimar_factor(_item(99), hist)
    assert not r["usa_knn"]  # los totales están cortos: no sirven
    assert r["factor_analogia"] == 1.0
    assert r["factores_por_tarea"]["armado_soldadura"]["factor_analogia"] == 2.0


def test_horas_no_medidas_no_cuentan_ni_por_tarea():
    hist = [_vecino(i, EJEMPLO, es_medido=False) for i in (1, 2, 3)]
    r = estimar_factor(_item(99), hist)
    assert not r["usa_knn"]
    assert r["factores_por_tarea"] == {}


def test_el_factor_por_tarea_reparte_mejor_que_el_del_item():
    r = evaluar_loo(generar_historial())
    tareas = r["por_tarea"]
    assert tareas["n_con_factor_propio"] > 0
    assert tareas["error_hibrido"] < tareas["error_item"]
