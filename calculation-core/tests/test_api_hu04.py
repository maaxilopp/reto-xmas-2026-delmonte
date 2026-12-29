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


class SesionContexto:
    def __init__(self):
        self.info = {}
        self.consultas: list[str] = []
        self.parametros = {
            "margen_error_pct": "10",
            "factor_complejidad_complejo": "1.3",
            "rango_min_electrodo": "0.75",
            "rango_max_electrodo": "1.5",
            "rango_min_mig": "0.83",
            "rango_max_mig": "1.25",
            "rango_min_tig": "0.81",
            "rango_max_tig": "1.3",
        }

    def execute(self, sentencia, parametros=None):
        sql = str(sentencia)
        self.consultas.append(sql.strip())
        minuscula = sql.lower()
        if "set transaction" in minuscula:
            return Resultado([])
        if "from regla_tiempo" in minuscula:
            filas = [
                {
                    "id": 1,
                    "tarea_id": 1,
                    "tarea_nombre": "corte",
                    "rubro": "taller",
                    "se_cuenta_por": "n_cortes",
                    "condicion": None,
                    "preparacion_min": Decimal("10"),
                    "min_oficial": Decimal("3"),
                    "min_medio_oficial": Decimal("0"),
                    "min_peon": Decimal("0"),
                    "activa": True,
                },
                {
                    "id": 2,
                    "tarea_id": 2,
                    "tarea_nombre": "soldadura",
                    "rubro": "taller",
                    "se_cuenta_por": "uniones",
                    "condicion": None,
                    "preparacion_min": Decimal("15"),
                    "min_oficial": Decimal("5"),
                    "min_medio_oficial": Decimal("0"),
                    "min_peon": Decimal("0"),
                    "activa": True,
                },
            ]
            if parametros and "regla_id" in parametros:
                filas = [fila for fila in filas if fila["id"] == parametros["regla_id"]]
            return Resultado(filas)
        if "from tarea" in minuscula:
            return Resultado(
                [
                    {"id": 1, "nombre": "corte", "rubro": "taller", "activa": True},
                    {"id": 2, "nombre": "soldadura", "rubro": "taller", "activa": True},
                ]
            )
        if "from rol" in minuscula:
            return Resultado([{"id": 1, "nombre": "oficial"}])
        if "from parametro" in minuscula:
            return Resultado(
                [{"clave": clave, "valor": valor} for clave, valor in self.parametros.items()]
            )
        return Resultado([])


def test_solo_con_item_usa_las_reglas_activas_de_la_base():
    app.dependency_overrides[get_db] = SesionContexto
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={"item": {"uniones": 10, "complejidad": "complejo"}},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    # (15 + 10 uniones × 5 min) × 1,3 / 60 = 84,5 / 60 h
    assert body["horas_reglas"] == pytest.approx(84.5 / 60)
    assert body["horas_sugeridas"] == pytest.approx(84.5 / 60 * 1.1)
    assert body["detalle"][0]["tarea"] == "soldadura"
    assert body["detalle"][0]["cantidad"] == 10
    # Corte no tiene el dato que cuenta su regla: se informa, no se toma como 0.
    assert body["sin_calcular"][0]["tarea"] == "corte"
    assert "n_cortes" in body["sin_calcular"][0]["motivo"]


def _estimar(monkeypatch, db, item, tareas):
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    body = {"tareas": tareas, "item": item, "margen_error_pct": 0}
    return client.post("/api/v1/estimaciones", json=body)


def _con_tipologia(parametros=None, rubro_soldadura="taller"):
    db = SesionContexto()
    db.parametros["factor_tipologia_compleja"] = "1.1"
    db.parametros.update(parametros or {})
    return db


COMPLEJO = {"uniones": 40, "caracteristicas": {"tipo_hoja": "Celosía "}}


@pytest.mark.parametrize("tareas", [[], [{"regla_id": 2}]])
@pytest.mark.parametrize(
    "item",
    [
        COMPLEJO,
        {"uniones": 40, "caracteristicas": {"tipo_hoja": "FRANCESA"}},
        {"uniones": 40, "tipo_trabajo": " Alero", "caracteristicas": {"forma": "Curvo"}},
    ],
)
def test_tipologia_compleja_multiplica_soldadura_de_fabricacion(monkeypatch, item, tareas):
    response = _estimar(monkeypatch, _con_tipologia(), item, tareas)
    assert response.status_code == 200
    soldadura = next(t for t in response.json()["detalle"] if t["tarea"] == "soldadura")
    # (15 + 40 uniones × 5) × (1 × 1,1) / 60 = 3,94 h
    assert soldadura["horas"] == pytest.approx(3.94, abs=0.005)


def test_tipologia_compleja_tambien_mueve_el_rango_de_soldadura(monkeypatch):
    item = {**COMPLEJO, "proceso_soldadura": "electrodo"}
    response = _estimar(monkeypatch, _con_tipologia(), item, [{"regla_id": 2}])
    soldadura = response.json()["detalle"][0]
    assert soldadura["horas_min"] == pytest.approx((15 + 200 * 0.75) * 1.1 / 60)
    assert soldadura["horas_max"] == pytest.approx((15 + 200 * 1.5) * 1.1 / 60)


def test_tipologia_no_toca_rubros_que_no_son_fabricacion(monkeypatch):
    db = _con_tipologia()
    original = db.execute

    def execute(sentencia, parametros=None):
        resultado = original(sentencia, parametros)
        for fila in resultado.filas:
            if "rubro" in fila and fila.get("tarea_nombre") == "soldadura":
                fila["rubro"] = "traslado"
        return resultado

    db.execute = execute
    response = _estimar(monkeypatch, db, COMPLEJO, [{"regla_id": 2}])
    assert response.json()["detalle"][0]["horas"] == pytest.approx((15 + 200) / 60)


def test_factor_manual_de_la_tarea_no_se_multiplica_por_tipologia(monkeypatch):
    tarea = {"regla_id": 2, "factor_complejidad": 1.5}
    response = _estimar(monkeypatch, _con_tipologia(), COMPLEJO, [tarea])
    assert response.json()["detalle"][0]["horas"] == pytest.approx((15 + 200) * 1.5 / 60)


def test_item_complejo_sin_parametro_de_tipologia_da_422(monkeypatch):
    response = _estimar(monkeypatch, SesionContexto(), COMPLEJO, [{"regla_id": 2}])
    assert response.status_code == 422
    assert "factor_tipologia_compleja" in response.json()["detail"]


@pytest.mark.parametrize("valor", ["abc", "nan", "inf", "0", "-1"])
def test_factor_de_tipologia_invalido_da_422(monkeypatch, valor):
    db = _con_tipologia({"factor_tipologia_compleja": valor})
    response = _estimar(monkeypatch, db, COMPLEJO, [{"regla_id": 2}])
    assert response.status_code == 422
    assert "factor_tipologia_compleja" in response.json()["detail"]


def test_item_normal_no_necesita_el_parametro_de_tipologia(monkeypatch):
    item = {"uniones": 40, "caracteristicas": {"tipo_hoja": "lisa"}}
    response = _estimar(monkeypatch, SesionContexto(), item, [{"regla_id": 2}])
    assert response.status_code == 200
    assert response.json()["detalle"][0]["horas"] == pytest.approx((15 + 200) / 60)


def test_regla_por_id_usa_el_margen_de_parametro_si_no_se_manda():
    app.dependency_overrides[get_db] = SesionContexto
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={"tareas": [{"regla_id": 2}], "item": {"uniones": 3}},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    # (15 + 3 × 5) / 60 = 30 / 60 h, con margen 10 % de la tabla parametro.
    assert body["horas_reglas"] == pytest.approx(30 / 60)
    assert body["horas_sugeridas"] == pytest.approx(30 / 60 * 1.1)


def test_el_request_reducido_no_escribe_en_la_base():
    db = SesionContexto()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post("/api/v1/estimaciones", json={"item": {"uniones": 10}})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert db.consultas[0].upper() == "SET TRANSACTION READ ONLY"
    assert not any(
        palabra in sql.upper()
        for sql in db.consultas
        for palabra in ("INSERT ", "UPDATE ", "DELETE ", "ALTER ", "DROP ", "TRUNCATE ")
    )


@pytest.mark.parametrize(
    "parametros",
    [
        {"margen_error_pct": "10"},
        {"margen_error_pct": "10", "factor_complejidad_complejo": "abc"},
        {"margen_error_pct": "10", "factor_complejidad_complejo": "0"},
    ],
)
def test_complejidad_sin_factor_valido_da_422_nombrando_el_parametro(parametros):
    db = SesionContexto()
    db.parametros = dict(parametros)
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={"item": {"uniones": 10, "complejidad": "complejo"}},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "factor_complejidad_complejo" in response.json()["detail"]


def test_margen_no_numerico_da_422_nombrando_el_parametro():
    db = SesionContexto()
    db.parametros = {"margen_error_pct": "abc", "factor_complejidad_complejo": "1.3"}
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post("/api/v1/estimaciones", json={"item": {"uniones": 10}})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "margen_error_pct" in response.json()["detail"]


def test_rango_con_parametro_invalido_da_422_nombrando_el_parametro():
    db = SesionContexto()
    db.parametros["rango_min_electrodo"] = "abc"
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 2}],
                "item": {"uniones": 40, "proceso_soldadura": "electrodo"},
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "rango_min_electrodo" in response.json()["detail"]


def test_estimacion_devuelve_rango_por_reglas_y_por_rol():
    app.dependency_overrides[get_db] = SesionContexto
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 2}],
                "item": {"uniones": 40, "proceso_soldadura": "electrodo"},
                "margen_error_pct": 10,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    # (15 + 40×5)/60 = 3,58 h; mínimo 2,75 h y máximo 5,25 h con los factores de parametro.
    assert body["horas_reglas"] == pytest.approx(215 / 60)
    assert body["horas_min"] == pytest.approx(165 / 60)
    assert body["horas_max"] == pytest.approx(315 / 60)
    # El margen solo mueve las horas sugeridas, no el rango.
    assert body["horas_sugeridas"] == pytest.approx(215 / 60 * 1.1)
    detalle = body["detalle"][0]
    assert detalle["horas_min"] == pytest.approx(165 / 60)
    assert detalle["horas_max"] == pytest.approx(315 / 60)
    assert detalle["rango_min"] == pytest.approx(0.75)
    assert detalle["rango_max"] == pytest.approx(1.5)
    assert detalle["horas_por_rol"] == pytest.approx({"oficial": 215 / 60})
    assert body["horas_por_rol"] == pytest.approx({"oficial": 215 / 60})


def test_soldadura_sin_parametro_de_rango_da_422_nombrando_el_parametro():
    db = SesionContexto()
    del db.parametros["rango_max_electrodo"]
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post(
            "/api/v1/estimaciones",
            json={
                "tareas": [{"regla_id": 2}],
                "item": {"uniones": 40, "proceso_soldadura": "electrodo"},
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "rango_max_electrodo" in response.json()["detail"]
    assert "no existe en la tabla parametro" in response.json()["detail"]
