"""Historial leído de la base cuando el pedido no lo trae."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.v1 import health
from app.api.v1.factor_analogia import buscar_historial_db
from app.application.factor_analogia import calcular_factor
from app.domain.proporcion_hueco import PerfilParaHueco, calcular_proporcion_hueco
from app.infrastructure.db.lectura_historial import LectorHistorialDb, datos_del_item
from app.infrastructure.db.session import BaseNoConfigurada
from app.main import app

ITEM = {"id": 1, "tipo_trabajo": "reja", "cantidad": 1, "peso_kg": 80.0, "complejidad": 2}


def _entrada(id_, peso, reales, reglas):
    return {
        "item": {"id": id_, "tipo_trabajo": "reja", "cantidad": 1, "peso_kg": peso,
                 "complejidad": 2},
        "horas_reales": reales,
        "horas_reglas": reglas,
    }  # fmt: skip


HISTORIAL = [_entrada(10, 70.0, 30.0, 26.0), _entrada(11, 85.0, 40.0, 33.0),
             _entrada(12, 90.0, 52.0, 40.0)]  # fmt: skip


# ------------------------------------------------------------------ caso de uso
def test_sin_historial_lo_busca():
    pedidos = []

    def buscar(item):
        pedidos.append(item)
        return HISTORIAL

    r = calcular_factor(ITEM, None, buscar)
    assert pedidos == [ITEM]
    assert r["usa_knn"] is True
    assert r["comparables"] == 3


@pytest.mark.parametrize("historial", [[], HISTORIAL])
def test_con_historial_no_busca(historial):
    def buscar(item):
        raise AssertionError("no tenía que leer la base")

    calcular_factor(ITEM, historial, buscar)


# ------------------------------------------------------------------ API
@pytest.fixture
def cliente():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_api_sin_historial_usa_la_base(cliente):
    app.dependency_overrides[buscar_historial_db] = lambda: lambda item: HISTORIAL
    r = cliente.post("/api/v1/factor-analogia", json={"item": ITEM})
    assert r.status_code == 200
    assert r.json()["usa_knn"] is True
    assert {x["item_historico_id"] for x in r.json()["referencias"]} == {10, 11, 12}


def test_api_historial_null_usa_la_base(cliente):
    app.dependency_overrides[buscar_historial_db] = lambda: lambda item: HISTORIAL
    r = cliente.post("/api/v1/factor-analogia", json={"item": ITEM, "historial": None})
    assert r.json()["comparables"] == 3


@pytest.mark.parametrize(
    "error", [BaseNoConfigurada("sin url"), OperationalError("SELECT", {}, Exception("caída"))]
)
def test_api_base_caida_503(cliente, error):
    def buscar(item):
        raise error

    app.dependency_overrides[buscar_historial_db] = lambda: buscar
    r = cliente.post("/api/v1/factor-analogia", json={"item": ITEM})
    assert r.status_code == 503


def test_api_con_historial_no_abre_la_base(cliente):
    def buscar(item):
        raise AssertionError("no tenía que leer la base")

    app.dependency_overrides[buscar_historial_db] = lambda: buscar
    r = cliente.post("/api/v1/factor-analogia", json={"item": ITEM, "historial": []})
    assert r.status_code == 200
    assert r.json()["usa_knn"] is False


# ------------------------------------------------------------------ armado del ítem
def test_datos_del_item_como_el_backend():
    fila = {
        "id": 7, "calculo_id": 3, "tipo_trabajo": "reja", "cantidad": 2,
        "ancho_m": Decimal("2.50"), "peso_kg": None, "complejidad": "complejo",
        "tercerizado": [], "caracteristicas": {}, "lleva_colocacion": False,
    }  # fmt: skip
    perfiles = [
        PerfilParaHueco(Decimal(3), "barra", True, Decimal(6)),
        PerfilParaHueco(Decimal(6), "m", False),
    ]
    assert datos_del_item(fila, perfiles) == {
        "id": 7,
        "tipo_trabajo": "reja",
        "cantidad": 2,
        "ancho_m": 2.5,
        "complejidad": 3,
        "lleva_colocacion": False,
        "proporcion_hueco": 0.75,  # 18 m huecos de 24 m
    }


def test_sin_dato_de_hueco_es_macizo():
    fila = {"id": 7, "tipo_trabajo": "reja"}
    assert datos_del_item(fila, [])["proporcion_hueco"] == 0.0
    assert calcular_proporcion_hueco([PerfilParaHueco(Decimal(1), "kg", None)]) is None


# ------------------------------------------------------------------ lector (base falsa)
class _Resultado:
    def __init__(self, filas):
        self.filas = filas

    def mappings(self):
        return self

    def all(self):
        return self.filas

    def __iter__(self):
        return iter(self.filas)


class _DbFalsa:
    def __init__(self, items, perfiles=(), reales=(), reglas=()):
        self.datos = {
            "FROM item i": items,
            "FROM lleva": list(perfiles),
            "FROM registro_horas": list(reales),
            "FROM detalle_estimacion": list(reglas),
        }
        self.sentencias = []

    def execute(self, sql, params=None):
        self.sentencias.append((str(sql), params))
        for clave, filas in self.datos.items():
            if clave in str(sql):
                return _Resultado(filas)
        return _Resultado([])


def _fila(id_):
    return {"id": id_, "calculo_id": 100 + id_, "tipo_trabajo": "reja", "cantidad": 1}


def test_lector_arma_el_historial_y_descarta_sin_horas():
    db = _DbFalsa(
        items=[_fila(10), _fila(11), _fila(12)],
        perfiles=[
            {
                "item_id": 10,
                "cantidad": Decimal(2),
                "unidad": "m",
                "hueco": True,
                "largo_barra_m": None,
            }
        ],  # fmt: skip
        reales=[(10, Decimal("30")), (11, Decimal("40"))],  # 12 sin horas reales
        reglas=[(10, Decimal("26")), (12, Decimal("40"))],  # 11 sin retroactiva
    )
    historial = LectorHistorialDb(db).historial(ITEM)
    assert historial == [
        {
            "item": {"id": 10, "tipo_trabajo": "reja", "cantidad": 1, "proporcion_hueco": 1.0},
            "horas_reales": 30.0,
            "horas_reglas": 26.0,
        }
    ]
    assert db.sentencias[0][0] == "SET TRANSACTION READ ONLY"
    assert db.sentencias[1][1] == {"tipo_trabajo": "reja", "item_id": 1}


def test_lector_id_no_entero_no_excluye_obra():
    db = _DbFalsa(items=[])
    assert LectorHistorialDb(db).historial({"id": "nuevo", "tipo_trabajo": "reja"}) == []
    assert db.sentencias[1][1]["item_id"] is None


# ------------------------------------------------------------------ /health/db
class _SesionFalsa:
    def __init__(self, falla=False):
        self.falla = falla

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, _sql):
        if self.falla:
            raise OperationalError("SELECT 1", {}, Exception("sin conexión"))


def test_health_db_ok(monkeypatch):
    monkeypatch.setattr(health.session, "nueva_sesion", lambda: _SesionFalsa())
    r = TestClient(app).get("/api/v1/health/db")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok"}


def test_health_db_sin_conexion_503(monkeypatch):
    monkeypatch.setattr(health.session, "nueva_sesion", lambda: _SesionFalsa(falla=True))
    assert TestClient(app).get("/api/v1/health/db").status_code == 503


def test_health_db_sin_url_503(monkeypatch):
    def sin_url():
        raise BaseNoConfigurada("DATABASE_URL no está configurada")

    monkeypatch.setattr(health.session, "nueva_sesion", sin_url)
    assert TestClient(app).get("/api/v1/health/db").status_code == 503
