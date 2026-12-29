from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_db
from app.main import app

client = TestClient(app)


class Resultado:
    def __init__(self, filas):
        self.filas = filas

    def mappings(self):
        return self

    def all(self):
        return self.filas

    def first(self):
        return self.filas[0] if self.filas else None


def _regla(id, tarea, cuenta, t, oficial, medio, peon):
    return {
        "id": id,
        "tarea_id": id,
        "tarea_nombre": tarea,
        "rubro": "taller",
        "se_cuenta_por": cuenta,
        "condicion": None,
        "preparacion_min": Decimal(t),
        "min_oficial": Decimal(oficial),
        "min_medio_oficial": Decimal(medio),
        "min_peon": Decimal(peon),
        "activa": True,
    }


# soldadura: T 30, oficial 8, peón 3 (medio oficial no participa)
# armado:    T 12, medio oficial 4, peón 2 (oficial no participa: T va al medio oficial)
# corte:     cuenta n_cortes, que el ítem no trae
REGLAS = [
    _regla(1, "soldadura", "uniones", "30", "8", "0", "3"),
    _regla(2, "armado", "uniones", "12", "0", "4", "2"),
    _regla(3, "corte", "n_cortes", "10", "5", "0", "0"),
]


class Sesion:
    def __init__(self):
        self.info = {}

    def execute(self, sentencia, parametros=None):
        sql = str(sentencia).lower()
        if "from regla_tiempo" in sql:
            filas = REGLAS
            if parametros and "regla_id" in parametros:
                filas = [f for f in REGLAS if f["id"] == parametros["regla_id"]]
            return Resultado(filas)
        if "from tarea" in sql:
            return Resultado(
                [
                    {"id": r["id"], "nombre": r["tarea_nombre"], "rubro": "taller", "activa": True}
                    for r in REGLAS
                ]
            )
        if "from parametro" in sql:
            return Resultado(
                [
                    {"clave": "margen_error_pct", "valor": "10"},
                    {"clave": "factor_complejidad_complejo", "valor": "1.3"},
                    {"clave": "rango_min_electrodo", "valor": "0.75"},
                    {"clave": "rango_max_electrodo", "valor": "1.5"},
                    {"clave": "rango_min_mig", "valor": "0.83"},
                    {"clave": "rango_max_mig", "valor": "1.25"},
                    {"clave": "rango_min_tig", "valor": "0.81"},
                    {"clave": "rango_max_tig", "valor": "1.3"},
                ]
            )
        return Resultado([])


def _post(body):
    app.dependency_overrides[get_db] = Sesion
    try:
        return client.post("/api/v1/estimaciones", json=body)
    finally:
        app.dependency_overrides.clear()


def test_un_rol_que_no_participa_no_aparece():
    body = _post({"tareas": [{"regla_id": 1}], "item": {"uniones": 10}}).json()
    # oficial: (30 + 10 × 8) / 60 = 110 / 60 h; peón: (10 × 3) / 60 = 0,5 h
    assert body["detalle"][0]["horas_por_rol"] == pytest.approx(
        {"oficial": 110 / 60, "peon": 30 / 60}
    )
    assert set(body["horas_por_rol"]) == {"oficial", "peon"}


def test_el_tiempo_de_preparacion_va_al_rol_de_mayor_categoria_que_participa():
    body = _post({"tareas": [{"regla_id": 2}], "item": {"uniones": 10}}).json()
    # medio oficial: (12 + 10 × 4) / 60 = 52 / 60 h; peón: (10 × 2) / 60 = 20 / 60 h
    assert body["detalle"][0]["horas_por_rol"] == pytest.approx(
        {"medio_oficial": 52 / 60, "peon": 20 / 60}
    )


def test_totales_por_rol_suman_las_tareas_y_no_las_no_calculadas():
    body = _post({"item": {"uniones": 10}}).json()
    # oficial 110/60 (soldadura); medio oficial 52/60 + peón 30/60 + 20/60 = 50/60.
    # corte no se calcula (falta n_cortes): su oficial no suma.
    assert body["horas_por_rol"] == pytest.approx(
        {"oficial": 110 / 60, "medio_oficial": 52 / 60, "peon": 50 / 60}
    )
    assert body["sin_calcular"][0]["tarea"] == "corte"
    # el total por rol coincide con las horas por reglas
    assert sum(body["horas_por_rol"].values()) == pytest.approx(body["horas_reglas"])
    assert body["horas_reglas"] == pytest.approx(212 / 60)


def test_la_complejidad_se_aplica_a_cada_rol():
    body = _post({"item": {"uniones": 10, "complejidad": "complejo"}}).json()
    # cada rol × 1,3: oficial 110/60 × 1,3; medio oficial 52/60 × 1,3; peón 50/60 × 1,3
    assert body["horas_por_rol"] == pytest.approx(
        {
            "oficial": 110 / 60 * 1.3,
            "medio_oficial": 52 / 60 * 1.3,
            "peon": 50 / 60 * 1.3,
        }
    )


def test_tarea_manual_no_tiene_horas_por_rol_y_conserva_sus_campos():
    body = _post(
        {"tareas": [{"tiempo_fijo_min": 10, "minutos_por_unidad": 3, "cantidad": 4}]}
    ).json()
    # (10 + 4 × 3) / 60 = 22 / 60 h, sin margen en horas_reglas
    assert body["horas_por_tarea"] == pytest.approx([22 / 60])
    assert body["horas_reglas"] == pytest.approx(22 / 60)
    assert body["horas_sugeridas"] == pytest.approx(22 / 60 * 1.1)
    assert body["detalle"][0]["horas"] == pytest.approx(22 / 60)
    assert body["detalle"][0]["horas_por_rol"] == {}
    assert body["horas_por_rol"] == {}


def test_tarea_manual_con_minutos_por_rol_conserva_los_roles():
    # ejemplo del ticket: T 30, 10 uniones, oficial 8, peón 3, F 1
    tarea = {"tiempo_fijo_min": 30, "min_oficial": 8, "min_peon": 3, "cantidad": 10}
    body = _post({"tareas": [tarea], "margen_error_pct": 0}).json()
    assert body["detalle"][0]["horas_por_rol"] == pytest.approx(
        {"oficial": 110 / 60, "peon": 30 / 60}
    )
    assert body["horas_por_rol"] == pytest.approx({"oficial": 110 / 60, "peon": 30 / 60})
    assert body["horas_reglas"] == pytest.approx(140 / 60)


def test_tarea_manual_con_minutos_totales_y_por_rol_es_422():
    tarea = {"tiempo_fijo_min": 30, "minutos_por_unidad": 11, "min_oficial": 8, "cantidad": 10}
    assert _post({"tareas": [tarea]}).status_code == 422


def test_tarea_manual_de_soldadura_da_el_mismo_rango_sola_o_con_una_regla():
    manual = {
        "tiempo_fijo_min": 15,
        "minutos_por_unidad": 5,
        "se_cuenta_por": "uniones",
        "tarea": "soldadura",
    }
    item = {"uniones": 40, "proceso_soldadura": "electrodo"}

    sola = _post({"tareas": [manual], "item": item}).json()
    con_regla = _post({"tareas": [manual, {"regla_id": 2}], "item": item}).json()

    manual_sola = sola["detalle"][0]
    manual_acompanada = next(
        fila
        for fila in con_regla["detalle"]
        if fila["tarea"] == "soldadura" and fila["regla_id"] is None
    )
    assert manual_sola["horas_min"] == pytest.approx(165 / 60)
    assert manual_sola["horas_max"] == pytest.approx(315 / 60)
    assert manual_sola["horas_por_rol"] == {}
    assert manual_sola["horas_min"] == pytest.approx(manual_acompanada["horas_min"])
    assert manual_sola["horas_max"] == pytest.approx(manual_acompanada["horas_max"])


def test_tarea_manual_con_roles_en_cero_es_manual_comun():
    # Sin roles que participen no se pierde Q·C ni se inventa {"oficial": ...}
    tarea = {
        "tiempo_fijo_min": 30,
        "minutos_por_unidad": 11,
        "min_oficial": 0,
        "min_peon": 0,
        "cantidad": 10,
    }
    body = _post({"tareas": [tarea], "margen_error_pct": 0}).json()
    assert body["detalle"][0]["horas_por_rol"] == {}
    assert body["horas_reglas"] == pytest.approx(140 / 60)


@pytest.mark.parametrize("campo", ["min_oficial", "min_medio_oficial", "min_peon"])
def test_tarea_manual_con_minutos_de_rol_negativos_es_422(campo):
    tarea = {"tiempo_fijo_min": 30, campo: -1, "cantidad": 10}
    assert _post({"tareas": [tarea]}).status_code == 422
