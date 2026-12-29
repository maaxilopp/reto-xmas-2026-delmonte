import pytest
from fastapi.testclient import TestClient

from app.domain.reglas import DatoInvalido
from app.infrastructure.db.session import get_db
from app.main import app

client = TestClient(app)
TAREA = {"tiempo_fijo_min": 30, "minutos_por_unidad": 8, "factor_complejidad": 1.5, "cantidad": 10}


class ResultadoVacio:
    def mappings(self):
        return self

    def all(self):
        return []

    def first(self):
        return None


class SesionVacia:
    """Base vacía: el endpoint ahora lee parámetros también para tareas manuales."""

    def __init__(self):
        self.info = {}

    def execute(self, *_args, **_kwargs):
        return ResultadoVacio()


def test_health_ok():
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_estimacion_por_reglas_con_margen():
    app.dependency_overrides[get_db] = SesionVacia
    try:
        r = client.post("/api/v1/estimaciones", json={"tareas": [TAREA], "margen_error_pct": 10})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    body = r.json()
    assert body["horas_reglas"] == pytest.approx(2.75)
    assert body["horas_sugeridas"] == pytest.approx(3.025)
    assert body["sin_calcular"] == []


def test_cantidad_negativa_422():
    tarea = {**TAREA, "cantidad": -1}
    assert client.post("/api/v1/estimaciones", json={"tareas": [tarea]}).status_code == 422


@pytest.mark.parametrize("factor", [0, -1])
def test_factor_no_positivo_422(factor):
    tarea = {**TAREA, "factor_complejidad": factor}
    assert client.post("/api/v1/estimaciones", json={"tareas": [tarea]}).status_code == 422


def test_sin_tareas_422():
    assert client.post("/api/v1/estimaciones", json={"tareas": []}).status_code == 422


class ResultadoRegla:
    def __init__(self, activa: bool, se_cuenta_por: str | None):
        self.activa = activa
        self.se_cuenta_por = se_cuenta_por

    def mappings(self):
        return self

    def first(self):
        return {
            "preparacion_min": 10,
            "min_oficial": 2,
            "min_medio_oficial": 0,
            "min_peon": 0,
            "activa": self.activa,
            "se_cuenta_por": self.se_cuenta_por,
            "condicion": None,
            "tarea": "soldadura",
        }


class SesionConRegla:
    def __init__(self, activa: bool, se_cuenta_por: str | None = "uniones"):
        self.activa = activa
        self.se_cuenta_por = se_cuenta_por

    def execute(self, *_args, **_kwargs):
        return ResultadoRegla(self.activa, self.se_cuenta_por)


def test_estimacion_rechaza_regla_inactiva():
    app.dependency_overrides[get_db] = lambda: SesionConRegla(False)
    try:
        response = client.post(
            "/api/v1/estimaciones", json={"tareas": [{"regla_id": 1, "cantidad": 3}]}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 422


def test_estimacion_usa_regla_activa_de_la_base():
    app.dependency_overrides[get_db] = lambda: SesionConRegla(True)
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 1}],
                "item": {"uniones": 3},
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["horas_reglas"] == pytest.approx(16 / 60)


def test_estimacion_cuenta_q_con_los_datos_del_item():
    app.dependency_overrides[get_db] = lambda: SesionConRegla(True, "uniones")
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 1, "cantidad": 999}],
                "item": {"uniones": 10},
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    assert response.status_code == 200
    # (10 min de preparación + 10 uniones × 2 min) / 60
    assert body["horas_reglas"] == pytest.approx(30 / 60)
    assert body["detalle"][0]["cantidad"] == 10
    assert body["detalle"][0]["se_cuenta_por"] == "uniones"


def test_estimacion_informa_si_falta_el_dato():
    app.dependency_overrides[get_db] = lambda: SesionConRegla(True, "uniones")
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={"tareas": [{"regla_id": 1}], "item": {"cantidad": 1}},
        )
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    assert response.status_code == 200
    assert body["horas_reglas"] == 0
    assert body["detalle"] == []
    assert "uniones" in body["sin_calcular"][0]["motivo"]


def test_estimacion_traslado_usa_la_distancia_del_calculo():
    app.dependency_overrides[get_db] = lambda: SesionConRegla(True, "km")
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 1}],
                "item": {"cantidad": 1},
                "distancia_km": 12,
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    # (10 + 12 km × 2 min) / 60
    assert body["detalle"][0]["cantidad"] == 12
    assert body["horas_reglas"] == pytest.approx(34 / 60)


def test_regla_manual_cuenta_por_unidad_del_item():
    app.dependency_overrides[get_db] = SesionVacia
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [
                    {"tiempo_fijo_min": 0, "minutos_por_unidad": 10, "se_cuenta_por": "ancho_m"}
                ],
                "item": {"cantidad": 2, "ancho_m": 3},
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    # 3 m × 2 unidades × 10 min = 60 min
    assert body["detalle"][0]["cantidad"] == 6
    assert body["horas_reglas"] == pytest.approx(1)


class SesionConReglaCondicion:
    def __init__(self, condicion: str | None, activa: bool = True):
        self.condicion = condicion
        self.activa = activa

    def execute(self, *_args, **_kwargs):
        return self

    def mappings(self):
        return self

    def first(self):
        return {
            "preparacion_min": 10,
            "min_oficial": 2,
            "min_medio_oficial": 0,
            "min_peon": 0,
            "activa": self.activa,
            "se_cuenta_por": "uniones",
            "condicion": self.condicion,
            "tarea": "soldadura",
        }


def test_estimacion_no_calcula_regla_si_no_cumple_condicion():
    # Regla de escalera sobre un portón: no participa (bug reportado en HU09).
    app.dependency_overrides[get_db] = lambda: SesionConReglaCondicion("tipo_trabajo=escalera")
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 1}],
                "item": {"tipo_trabajo": "porton", "uniones": 10},
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["horas_reglas"] == 0
    assert body["detalle"] == []
    assert body["no_aplica"][0]["motivo"] == "la condición de la regla no se cumple"
    assert body["no_aplica"][0]["tipo"] == "condicion_no_cumple"
    assert body["parcial"] is False


def test_estimacion_calcula_regla_cuando_cumple_condicion():
    # Misma regla de escalera, el ítem sí es escalera: (10 + 10*2) / 60 = 0.5 h
    app.dependency_overrides[get_db] = lambda: SesionConReglaCondicion("tipo_trabajo=escalera")
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 1}],
                "item": {"tipo_trabajo": "escalera", "uniones": 10},
                "margen_error_pct": 0,
            },
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["horas_reglas"] == pytest.approx(30 / 60)
    assert body["sin_calcular"] == []


def test_complejidad_es_texto_y_no_numero():
    tarea = {"tiempo_fijo_min": 1, "minutos_por_unidad": 1, "cantidad": 1}
    app.dependency_overrides[get_db] = SesionVacia
    try:
        ok = client.post(
            "/api/v1/estimaciones", json={"tareas": [tarea], "item": {"complejidad": "complejo"}}
        )
        mal = client.post(
            "/api/v1/estimaciones", json={"tareas": [tarea], "item": {"complejidad": 2}}
        )
    finally:
        app.dependency_overrides.clear()
    assert ok.status_code == 200
    assert mal.status_code == 422


def test_infinito_en_el_cuerpo_da_422():
    cuerpo = '{"tareas":[{"tiempo_fijo_min":1,"minutos_por_unidad":1,"cantidad":Infinity}]}'
    r = client.post(
        "/api/v1/estimaciones", content=cuerpo, headers={"content-type": "application/json"}
    )
    assert r.status_code == 422


def test_regla_id_fuera_de_int4_da_422():
    r = client.post("/api/v1/estimaciones", json={"tareas": [{"regla_id": 2**31}]})
    assert r.status_code == 422


def test_dato_invalido_del_dominio_es_422(monkeypatch):
    def _falla(*_args):
        raise DatoInvalido("la cantidad del ítem no puede ser negativa")

    monkeypatch.setattr("app.application.estimar.cantidad_contada", _falla)
    app.dependency_overrides[get_db] = SesionVacia
    body = {
        "tareas": [{"tiempo_fijo_min": 10, "minutos_por_unidad": 2, "se_cuenta_por": "uniones"}],
        "item": {"cantidad": 1, "uniones": 3},
    }
    try:
        response = client.post("/api/v1/estimaciones", json=body)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 422
    assert "negativa" in response.json()["detail"]


# ---------------------------------------------------------------------------
# Reglas iniciales de Delmonte por el endpoint (#13, #7, #8)
# ---------------------------------------------------------------------------

from decimal import Decimal  # noqa: E402

from tests.test_api_hu04 import Resultado  # noqa: E402
from tests.test_estimacion import PARAMETROS_RANGO, SEMILLA  # noqa: E402

PARAMETROS_BASE = {
    "margen_error_pct": "10",
    "factor_complejidad_sencillo": "0.85",
    "factor_complejidad_intermedio": "1",
    "factor_complejidad_complejo": "1.3",
    **PARAMETROS_RANGO,
}


class SesionSemilla:
    """Base con las reglas iniciales del backend (las inactivas solo se leen por id)."""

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
                    "preparacion_min": Decimal(str(t)),
                    "min_oficial": Decimal(str(of)),
                    "min_medio_oficial": Decimal(str(mo)),
                    "min_peon": Decimal(str(pe)),
                    "activa": activa,
                }
                for i, (nombre, rubro, cuenta, condicion, t, of, mo, pe, activa) in SEMILLA.items()
            ]
            if parametros and "regla_id" in parametros:
                return Resultado([f for f in filas if f["id"] == parametros["regla_id"]])
            return Resultado([f for f in filas if f["activa"]])
        if "from parametro" in sql:
            return Resultado([{"clave": k, "valor": v} for k, v in PARAMETROS_BASE.items()])
        return Resultado([])


@pytest.fixture
def semilla():
    app.dependency_overrides[get_db] = SesionSemilla
    yield
    app.dependency_overrides.clear()


def _estimar(body):
    return client.post("/api/v1/estimaciones", json=body)


@pytest.mark.usefixtures("semilla")
@pytest.mark.parametrize(
    ("complejidad", "minutos"),
    [
        # Soldadura electrodo (regla 2), 10 uniones: (15 + 10 × 5) = 65 min antes de F
        ("sencillo", 55.25),  # F = 0,85: 65 × 0,85
        ("intermedio", 65),  # F = 1
        ("complejo", 84.5),  # F = 1,3: 65 × 1,3
    ],
)
def test_cada_complejidad_aplica_su_factor_de_parametro(complejidad, minutos):
    item = {"uniones": 10, "proceso_soldadura": "electrodo", "complejidad": complejidad}
    r = _estimar({"tareas": [{"regla_id": 2}], "item": item, "margen_error_pct": 0})
    assert r.status_code == 200
    body = r.json()
    assert (
        body["detalle"][0]["factor_complejidad"]
        == {
            "sencillo": 0.85,
            "intermedio": 1,
            "complejo": 1.3,
        }[complejidad]
    )
    assert body["horas_por_rol"] == pytest.approx({"oficial": minutos / 60})


@pytest.mark.usefixtures("semilla")
def test_complejidad_no_admitida_422():
    item = {"uniones": 10, "complejidad": "extremo"}
    assert _estimar({"tareas": [{"regla_id": 2}], "item": item}).status_code == 422


@pytest.mark.usefixtures("semilla")
def test_respuesta_explica_t_c_q_f_condicion_y_roles():
    # Pintura (regla 6) sobre 2 unidades de 2 × 1,5 m, complejo (F = 1,3):
    # Q = 6 m²; (10 + 6 × 8) × 1,3 = 75,4 min = 1,2567 h, todo del medio oficial
    item = {"cantidad": 2, "ancho_m": 2, "alto_m": 1.5, "complejidad": "complejo"}
    body = _estimar({"tareas": [{"regla_id": 6}], "item": item, "margen_error_pct": 0}).json()
    t = body["detalle"][0]
    assert (t["tiempo_preparacion_min"], t["cantidad"], t["minutos_por_unidad"]) == (10, 6, 8)
    assert t["factor_complejidad"] == 1.3
    assert t["minutos_por_rol"] == {"medio_oficial": 8}
    assert t["rol_preparacion"] == "medio_oficial"
    assert t["condicion"] is None and t["condiciones"] == []
    assert t["horas_por_rol"] == pytest.approx({"medio_oficial": 75.4 / 60})
    assert t["explicacion"]
    assert body["parcial"] is False and body["no_aplica"] == []


@pytest.mark.usefixtures("semilla")
def test_regla_que_no_aplica_va_a_no_aplica_y_no_deja_parcial():
    # Ítem con electrodo: la regla MIG (3) no aplica y la de electrodo (2) sí.
    item = {"uniones": 10, "proceso_soldadura": "electrodo"}
    body = _estimar({"tareas": [{"regla_id": 2}, {"regla_id": 3}], "item": item}).json()
    assert [t["regla_id"] for t in body["detalle"]] == [2]
    assert body["detalle"][0]["condiciones"] == [
        {
            "campo": "proceso_soldadura",
            "operador": "=",
            "valor_regla": "electrodo|tig",
            "valor_item": "electrodo",
        }
    ]
    assert [(o["regla_id"], o["tipo"]) for o in body["no_aplica"]] == [(3, "condicion_no_cumple")]
    assert body["sin_calcular"] == []
    assert body["parcial"] is False


@pytest.mark.usefixtures("semilla")
def test_sin_proceso_de_soldadura_es_parcial():
    body = _estimar({"tareas": [{"regla_id": 2}], "item": {"uniones": 10}}).json()
    assert body["detalle"] == []
    assert body["sin_calcular"][0]["tipo"] == "dato_faltante"
    assert "proceso_soldadura" in body["sin_calcular"][0]["motivo"]
    assert body["parcial"] is True


@pytest.mark.usefixtures("semilla")
def test_varios_items_traslado_una_vez_y_parcial_por_item():
    # Reja MIG con colocación: corte (10 + 4 × 3) = 22 min; soldadura (15 + 10 × 4,2) = 57 min
    # Escalera sin `uniones`: la soldadura queda sin calcular (parcial); su corte sí: 22 min.
    # Traslado de 20 km una sola vez: (10 + 20 × 5) = 110 min de peón.
    reja = {"id": "reja", "n_cortes": 4, "uniones": 10, "proceso_soldadura": "mig"}
    escalera = {"id": "escalera", "n_cortes": 4, "proceso_soldadura": "mig"}
    tareas = [{"regla_id": 1}, {"regla_id": 3}, {"regla_id": 7}]
    items = [{**i, "lleva_colocacion": True, "tareas": tareas} for i in (reja, escalera)]
    body = _estimar({"distancia_km": 20, "items": items}).json()
    assert len(body["calculo"]["detalle"]) == 1
    assert body["calculo"]["horas_por_rol"] == pytest.approx({"peon": 110 / 60})
    assert [i["parcial"] for i in body["items"]] == [False, True]
    assert body["items"][1]["detalle"][0]["tarea"] == "corte"
    assert body["items"][1]["sin_calcular"][0]["tipo"] == "dato_faltante"
    # Total por rol con estimación parcial: solo lo calculado (sin horas inventadas)
    # oficial: 22 + 57 + 22 = 101 min; peón: 110 min, una sola vez
    assert body["horas_por_rol"] == pytest.approx({"oficial": 101 / 60, "peon": 110 / 60})
    assert body["parcial"] is True
