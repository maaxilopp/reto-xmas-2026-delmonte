from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import estimar as api
from app.application.estimar_calculo import (
    CalculoNoExiste,
    CalculoSinItems,
    ConfiguracionIncompleta,
    ModuloCalculoCaido,
)
from app.infrastructure.db.session import get_db
from app.main import app

TOKEN = {"Authorization": "Bearer token-del-usuario"}


class CatalogoFalso:
    def __init__(self, db):
        pass

    def parametros(self):
        return {}

    def nombres_de_tareas(self):
        return {}

    def nombres_de_roles(self):
        return {1: "oficial", 3: "peón"}


@pytest.fixture
def client(monkeypatch):
    # Sin base y sin determinista: acá solo se prueba cómo responde la API.
    # El login lo pone el conftest.py del proyecto, no hace falta hacer nada acá.
    app.dependency_overrides[get_db] = lambda: SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(api, "CatalogoRepositorio", CatalogoFalso)
    yield TestClient(app)
    app.dependency_overrides.clear()


def _fallar_con(monkeypatch, error):
    def estimar_calculo(*args, **kwargs):
        raise error

    monkeypatch.setattr(api, "estimar_calculo", estimar_calculo)


@pytest.mark.parametrize(
    "error, codigo",
    [
        (CalculoNoExiste("El cálculo no existe"), 404),
        (CalculoSinItems("El cálculo no tiene ítems"), 409),
        (ConfiguracionIncompleta("El Core devolvió la regla 9, que no está en el catálogo"), 409),
        (ModuloCalculoCaido(), 502),
    ],
)
def test_errores_con_su_codigo(client, monkeypatch, error, codigo):
    _fallar_con(monkeypatch, error)
    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)
    assert r.status_code == codigo
    assert "detail" in r.json()


def test_el_detalle_dice_que_dato_falta(client, monkeypatch):
    _fallar_con(
        monkeypatch,
        ConfiguracionIncompleta("El Core devolvió la regla 9, que no está en el catálogo"),
    )
    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)
    assert r.json() == {"detail": "El Core devolvió la regla 9, que no está en el catálogo"}


def test_id_enorme_es_422(client):
    assert client.post("/api/v1/calculos/99999999999/estimar", headers=TOKEN).status_code == 422


def test_estimacion_creada(client, monkeypatch):
    detalle = lambda rol, horas: SimpleNamespace(  # noqa: E731
        item_id=10,
        tarea_id=1,
        rol_id=rol,
        horas_reglas=Decimal(horas),
        horas_sugeridas=Decimal(horas),
        horas_min=None,
        horas_max=None,
        metodo="reglas",
    )
    estimacion = SimpleNamespace(
        id=7,
        calculo_id=1,
        tipo="original",
        version_reglas="reglas-abc",
        metodo="reglas",
        confianza="por_parametros",
        margen_error_pct=Decimal("10"),
        total_horas=Decimal("96"),
        horas_min=Decimal("90"),
        horas_max=Decimal("100"),
        aviso="Ítem 1: Pintura: falta superficie",
        detalles=[detalle(1, "60"), detalle(3, "36")],
        creado_en=datetime(2026, 12, 10, 12, 0),
    )
    monkeypatch.setattr(api, "estimar_calculo", lambda *a, **k: estimacion)

    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)

    assert r.status_code == 201
    cuerpo = r.json()
    assert cuerpo["total_horas"] == "96"
    assert cuerpo["tipo"] == "original"
    assert (cuerpo["horas_min"], cuerpo["horas_max"], cuerpo["confianza"]) == (
        "90",
        "100",
        "por_parametros",
    )
    assert cuerpo["aviso"] == "Ítem 1: Pintura: falta superficie"
    # "96 h: 60 de oficial y 36 de peón"
    assert [(x["rol"], x["horas"]) for x in cuerpo["horas_por_rol"]] == [
        ("oficial", "60"),
        ("peón", "36"),
    ]
    assert len(cuerpo["detalles"]) == 2
    assert all(d["horas_min"] is None for d in cuerpo["detalles"])  # sin rango


def test_reenvia_el_token_al_core(client, monkeypatch):
    enviados = []
    monkeypatch.setattr(api, "pedir_al_core", lambda payload, token: enviados.append(token))
    monkeypatch.setattr(api, "CalculoRepositorio", lambda db: None)
    monkeypatch.setattr(api, "NuevaEstimacionRepositorio", lambda db: None)

    def estimar_calculo(calculo_id, calculos, estimaciones, core, catalogo, margen, **_):
        core({})
        raise CalculoNoExiste("corta acá")

    monkeypatch.setattr(api, "estimar_calculo", estimar_calculo)
    client.post("/api/v1/calculos/1/estimar", headers=TOKEN)
    assert enviados == ["token-del-usuario"]


@pytest.mark.sin_sesion
def test_sin_token_es_401(client):
    assert client.post("/api/v1/calculos/1/estimar").status_code == 401
