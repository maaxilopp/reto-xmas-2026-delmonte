from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_db
from app.main import app
from tests.test_api_hu04 import Resultado

client = TestClient(app)

REGLAS = [
    # soldadura: (15 + uniones × 5) / 60 h, solo oficial
    ("soldadura", "taller", "uniones", None, 15, 5, 0, 0),
    # traslado: (60 + km × 30) / 60 h de oficial y km × 6 / 60 h de peón
    ("traslado", "traslado", "km", "lleva_colocacion=si", 60, 30, 0, 6),
]


class SesionCalculo:
    def __init__(self):
        self.info = {}

    def execute(self, sentencia, parametros=None):
        sql = str(sentencia).lower()
        if "from regla_tiempo" in sql:
            filas = [
                {
                    "id": i,
                    "tarea_id": i,
                    "tarea_nombre": nombre,
                    "rubro": rubro,
                    "se_cuenta_por": cuenta,
                    "condicion": condicion,
                    "preparacion_min": Decimal(t),
                    "min_oficial": Decimal(of),
                    "min_medio_oficial": Decimal(mo),
                    "min_peon": Decimal(pe),
                    "activa": True,
                }
                for i, (nombre, rubro, cuenta, condicion, t, of, mo, pe) in enumerate(REGLAS, 1)
            ]
            if parametros and "regla_id" in parametros:
                filas = [f for f in filas if f["id"] == parametros["regla_id"]]
            return Resultado(filas)
        if "from parametro" in sql:
            return Resultado([{"clave": "margen_error_pct", "valor": "10"}])
        return Resultado([])


@pytest.fixture(autouse=True)
def _db():
    app.dependency_overrides[get_db] = SesionCalculo
    yield
    app.dependency_overrides.clear()


def _item(id, uniones, **extra):
    return {"id": id, "uniones": uniones, "lleva_colocacion": True, **extra}


def _post(body):
    return client.post("/api/v1/estimaciones", json=body)


def test_tres_items_cuentan_el_traslado_una_sola_vez():
    body = {
        "distancia_km": 10,
        "items": [_item("reja", 10), _item("porton", 20), _item(7, 30)],
    }
    response = _post(body)
    assert response.status_code == 200
    r = response.json()

    # Traslado de la obra: oficial (60 + 10×30)/60 = 6 h, peón 10×6/60 = 1 h → 7 h, una vez.
    assert len(r["calculo"]["detalle"]) == 1
    assert r["calculo"]["detalle"][0]["tarea"] == "traslado"
    assert r["calculo"]["horas_reglas"] == pytest.approx(7)
    assert r["calculo"]["horas_por_rol"] == pytest.approx({"oficial": 6, "peon": 1})

    assert [i["id"] for i in r["items"]] == ["reja", "porton", 7]
    # Soldadura de cada ítem: (15 + uniones×5)/60; sin traslado en su detalle.
    horas = [i["horas_reglas"] for i in r["items"]]
    assert horas == pytest.approx([65 / 60, 115 / 60, 165 / 60])
    assert all([t["tarea"] for t in i["detalle"]] == ["soldadura"] for i in r["items"])
    # El traslado se reparte en partes iguales y el reparto suma el bloque.
    repartos = [i["traslado_asignado"] for i in r["items"]]
    assert [x["horas"] for x in repartos] == pytest.approx([7 / 3] * 3)
    assert repartos[0]["horas_por_rol"] == pytest.approx({"oficial": 2, "peon": 1 / 3})

    # Total del cálculo = ítems + traslado (una vez), con horas por rol y sin margen.
    assert r["horas_reglas"] == pytest.approx(345 / 60 + 7)
    assert r["horas_por_rol"] == pytest.approx({"oficial": 345 / 60 + 6, "peon": 1})
    assert r["horas_min"] == pytest.approx(r["horas_reglas"])
    assert r["horas_max"] == pytest.approx(r["horas_reglas"])
    assert "horas_sugeridas" not in r
    assert r["parcial"] is False


def test_solo_los_items_con_colocacion_reciben_traslado():
    body = {
        "distancia_km": 10,
        "items": [_item("a", 10), _item("b", 10, lleva_colocacion=False)],
    }
    r = _post(body).json()
    assert r["calculo"]["horas_reglas"] == pytest.approx(7)
    assert r["items"][0]["traslado_asignado"]["horas"] == pytest.approx(7)
    assert r["items"][1]["traslado_asignado"]["horas"] == 0
    assert r["items"][1]["parcial"] is False


def test_un_item_con_datos_insuficientes_es_parcial_y_no_afecta_a_los_demas():
    body = {"distancia_km": 10, "items": [_item("ok", 10), _item("falta", None)]}
    r = _post(body).json()
    ok, falta = r["items"]
    assert (ok["parcial"], falta["parcial"]) == (False, True)
    assert "uniones" in falta["sin_calcular"][0]["motivo"]
    assert ok["horas_reglas"] == pytest.approx(65 / 60)
    assert r["parcial"] is True


def test_traslado_sin_distancia_se_informa_una_vez_y_marca_parcial():
    r = _post({"items": [_item("a", 10), _item("b", 10)]}).json()
    assert r["calculo"]["detalle"] == []
    assert len(r["calculo"]["sin_calcular"]) == 1
    assert "km" in r["calculo"]["sin_calcular"][0]["motivo"]
    assert all(i["parcial"] for i in r["items"])


def test_tareas_explicitas_por_item_y_traslado_manual():
    manual = {"tarea": "traslado", "tiempo_fijo_min": 60, "minutos_por_unidad": 0, "cantidad": 1}
    body = {
        "items": [
            {**_item("a", 10), "tareas": [{"regla_id": 1}, manual]},
            {**_item("b", 20), "tareas": [{"regla_id": 1}, manual]},
        ]
    }
    r = _post(body).json()
    assert len(r["calculo"]["detalle"]) == 1  # el mismo traslado manual no se duplica
    assert r["calculo"]["horas_reglas"] == pytest.approx(1)
    assert r["items"][0]["traslado_asignado"]["horas"] == pytest.approx(0.5)


def test_un_solo_item_en_items():
    r = _post({"distancia_km": 10, "items": [_item("a", 10)]}).json()
    assert r["horas_reglas"] == pytest.approx(65 / 60 + 7)


def test_el_endpoint_de_un_item_sigue_igual():
    r = _post({"item": {"uniones": 10}, "distancia_km": 10}).json()
    assert "horas_sugeridas" in r and "items" not in r


@pytest.mark.parametrize(
    "body",
    [
        {"items": []},
        {"items": [{"uniones": 1}]},  # sin id
        {"items": [_item("a", 1), _item("a", 2)]},  # id repetido
        {"items": [_item("a", -1)]},
        {"items": [_item("a", 1)], "distancia_km": -5},
        {"items": [_item("a", 1)], "item": {"uniones": 1}},
        {"items": [_item("a", 1)], "margen_error_pct": 10},
        {"items": [{**_item("a", 1), "tareas": [{"regla_id": 99}]}]},  # regla inexistente
    ],
)
def test_request_invalido_da_422(body):
    assert _post(body).status_code == 422


def test_sin_token_da_401():
    sin_token = TestClient(app)
    response = sin_token.post("/api/v1/estimaciones", json={"items": [_item("a", 1)]})
    assert response.status_code == 401
