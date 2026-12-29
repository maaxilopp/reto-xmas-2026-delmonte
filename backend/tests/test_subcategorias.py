import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.models import Subcategoria, TipoTrabajo
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/tipos-trabajo"


@pytest.fixture
def api_con_db(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    TipoTrabajo.__table__.create(engine)
    Subcategoria.__table__.create(engine)
    sesion = sessionmaker(engine, autoflush=False, expire_on_commit=False)

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    try:
        with TestClient(app) as cliente:
            yield cliente
    finally:
        engine.dispose()


def tipo(cliente, codigo="porton", nombre="Portón"):
    r = cliente.post(URL, json={"codigo": codigo, "nombre": nombre})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_crear_listar_y_aparece_en_el_tipo(api_con_db):
    c = api_con_db
    t = tipo(c)
    r = c.post(f"{URL}/{t}/subcategorias", json={"nombre": "Corredizo"})
    assert r.status_code == 201
    sub = r.json()
    assert sub == {"id": sub["id"], "nombre": "Corredizo"}
    assert c.get(f"{URL}/{t}/subcategorias").json() == [sub]
    assert c.get(f"{URL}/{t}").json()["subcategorias"] == [sub]
    assert c.get(URL).json()[0]["subcategorias"] == [sub]


def test_tipo_sin_subcategorias_da_lista_vacia(api_con_db):
    c = api_con_db
    t = tipo(c)
    assert c.get(f"{URL}/{t}/subcategorias").json() == []
    assert c.get(f"{URL}/{t}").json()["subcategorias"] == []


def test_nombre_repetido_da_409_sin_distinguir_mayusculas(api_con_db):
    c = api_con_db
    t = tipo(c)
    c.post(f"{URL}/{t}/subcategorias", json={"nombre": "Corredizo"})
    r = c.post(f"{URL}/{t}/subcategorias", json={"nombre": "corredizo"})
    assert r.status_code == 409


def test_mismo_nombre_en_otro_tipo_se_permite(api_con_db):
    c = api_con_db
    a, b = tipo(c), tipo(c, "puerta", "Puerta")
    assert c.post(f"{URL}/{a}/subcategorias", json={"nombre": "Doble"}).status_code == 201
    assert c.post(f"{URL}/{b}/subcategorias", json={"nombre": "Doble"}).status_code == 201


@pytest.mark.parametrize(
    "cuerpo", [{}, {"nombre": "   "}, {"nombre": "x" * 81}, {"nombre": "a\x00"}]
)
def test_nombre_invalido_da_422(api_con_db, cuerpo):
    c = api_con_db
    t = tipo(c)
    assert c.post(f"{URL}/{t}/subcategorias", json=cuerpo).status_code == 422


def test_eliminar(api_con_db):
    c = api_con_db
    t = tipo(c)
    s = c.post(f"{URL}/{t}/subcategorias", json={"nombre": "Corredizo"}).json()["id"]
    assert c.delete(f"{URL}/{t}/subcategorias/{s}").status_code == 204
    assert c.get(f"{URL}/{t}/subcategorias").json() == []
    assert c.delete(f"{URL}/{t}/subcategorias/{s}").status_code == 404


def test_eliminar_de_otro_tipo_da_404(api_con_db):
    c = api_con_db
    a, b = tipo(c), tipo(c, "puerta", "Puerta")
    s = c.post(f"{URL}/{a}/subcategorias", json={"nombre": "Corredizo"}).json()["id"]
    assert c.delete(f"{URL}/{b}/subcategorias/{s}").status_code == 404
    assert len(c.get(f"{URL}/{a}/subcategorias").json()) == 1


def test_tipo_inexistente_da_404(api_con_db):
    c = api_con_db
    assert c.get(f"{URL}/99/subcategorias").status_code == 404
    assert c.post(f"{URL}/99/subcategorias", json={"nombre": "X"}).status_code == 404
    assert c.delete(f"{URL}/99/subcategorias/1").status_code == 404


@pytest.mark.sin_sesion
def test_sin_sesion_da_401():
    c = TestClient(app, raise_server_exceptions=False)
    assert c.get(f"{URL}/1/subcategorias").status_code == 401
    assert c.post(f"{URL}/1/subcategorias", json={"nombre": "X"}).status_code == 401
    assert c.delete(f"{URL}/1/subcategorias/1").status_code == 401
