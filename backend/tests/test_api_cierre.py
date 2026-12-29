from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import cierre as api
from app.application.errores import Conflicto, NoEncontrado
from app.application.finalizar_calculo import (
    DesvioItem,
    DesvioRol,
    ResultadoCierre,
)
from app.domain.desvios import calcular_desvio
from app.infrastructure.db.session import get_db
from app.main import app

TOKEN = {"Authorization": "Bearer token-del-usuario"}


class RepoFalso:
    def __init__(self, db):
        pass

    def nombres_de_roles(self):
        return {1: "oficial", 3: "peón"}


class SesionFalsa:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


@pytest.fixture
def db():
    return SesionFalsa()


@pytest.fixture
def client(monkeypatch, db):
    # Sin base: acá solo se prueba cómo responde la API. El login lo pone el conftest.
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(api, "CierreRepositorio", RepoFalso)
    monkeypatch.setattr(api, "generar_retroactiva", lambda *a: None)  # Core sin respuesta
    yield TestClient(app)
    app.dependency_overrides.clear()


def _fallar_con(monkeypatch, error):
    def finalizar_calculo(*args, **kwargs):
        raise error

    monkeypatch.setattr(api, "finalizar_calculo", finalizar_calculo)


@pytest.mark.parametrize(
    "error, codigo",
    [
        (NoEncontrado("El cálculo no existe"), 404),
        (Conflicto("El cálculo no tiene horas reales registradas"), 409),
        (Conflicto("No se puede finalizar un cálculo en estado terminado"), 409),
    ],
)
def test_errores_con_su_codigo_y_sin_commit(client, monkeypatch, db, error, codigo):
    _fallar_con(monkeypatch, error)
    r = client.post("/api/v1/calculos/1/realizar", headers=TOKEN)
    assert r.status_code == codigo
    assert r.json() == {"detail": str(error)}
    assert db.commits == 0


def test_id_enorme_es_422(client):
    assert client.post("/api/v1/calculos/99999999999/realizar", headers=TOKEN).status_code == 422


def test_cierre_ok(client, monkeypatch, db):
    desvio = calcular_desvio(Decimal("20"), Decimal("25"))
    sin_rol = calcular_desvio(Decimal("0"), Decimal("2"))
    resultado = ResultadoCierre(
        calculo_id=1,
        estado="terminado",
        estimacion_id=9,
        total=desvio,
        items=[
            DesvioItem(10, 1, "Portón", desvio, [DesvioRol(1, desvio), DesvioRol(None, sin_rol)])
        ],
    )
    monkeypatch.setattr(api, "finalizar_calculo", lambda *a, **k: resultado)

    r = client.post("/api/v1/calculos/1/realizar", headers=TOKEN)

    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["estado"] == "terminado"
    assert (cuerpo["total"]["desvio_horas"], cuerpo["total"]["desvio_pct"]) == ("5", "25.00")
    item = cuerpo["items"][0]
    assert (item["nro_item"], item["nombre"]) == (1, "Portón")
    assert [(x["rol"], x["desvio_pct"]) for x in item["por_rol"]] == [
        ("oficial", "25.00"),
        ("Sin rol", None),
    ]
    assert db.commits == 1


def test_cierre_con_retroactiva_generada(client, monkeypatch):
    desvio = calcular_desvio(Decimal("20"), Decimal("25"))
    resultado = ResultadoCierre(1, "terminado", 9, desvio, [])
    monkeypatch.setattr(api, "finalizar_calculo", lambda *a, **k: resultado)
    pedidos = []

    def generar(db, calculo_id, core):
        pedidos.append((calculo_id, core))
        return 15

    monkeypatch.setattr(api, "generar_retroactiva", generar)
    monkeypatch.setattr(api, "pedir_al_core", lambda payload, token: (payload, token))

    cuerpo = client.post("/api/v1/calculos/1/realizar", headers=TOKEN).json()

    assert (cuerpo["estimacion_retroactiva"], cuerpo["estimacion_retroactiva_id"]) == (
        "generada",
        15,
    )
    assert pedidos[0][1]({"x": 1}) == ({"x": 1}, "token-del-usuario")  # reenvía el Bearer


def test_cierre_con_core_caido_queda_pendiente(client, monkeypatch, db):
    desvio = calcular_desvio(Decimal("20"), Decimal("25"))
    resultado = ResultadoCierre(1, "terminado", 9, desvio, [])
    monkeypatch.setattr(api, "finalizar_calculo", lambda *a, **k: resultado)

    r = client.post("/api/v1/calculos/1/realizar", headers=TOKEN)

    assert r.status_code == 200
    assert r.json()["estado"] == "terminado"
    assert r.json()["estimacion_retroactiva"] == "pendiente"
    assert db.commits == 1


def test_sin_token_es_401(client):
    assert client.post("/api/v1/calculos/1/realizar").status_code == 401
