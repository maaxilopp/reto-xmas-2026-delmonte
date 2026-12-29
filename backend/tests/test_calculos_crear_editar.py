from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.models import Calculo, Usuario
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/calculos"
DATOS = {
    "nombre": "Portón de garage",
    "referencia": "P-001",
    "origen": "manual",
    "fecha": "2026-12-09",
    "distancia_km": "12.50",
}


@pytest.fixture
def api_con_db(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Usuario.__table__.create(engine)
    Calculo.__table__.create(engine)
    sesion = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    with sesion.begin() as db:
        db.add_all(
            [
                Usuario(id=1, nombre="Activo", cedula="12345672", password_hash="test"),
                Usuario(
                    id=2,
                    nombre="Inactivo",
                    cedula="23456781",
                    password_hash="test",
                    activo=False,
                ),
            ]
        )

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    try:
        with TestClient(app) as cliente:
            yield cliente, sesion
    finally:
        engine.dispose()


def test_crear_calculo(api_con_db):
    cliente, sesion = api_con_db
    respuesta = cliente.post(URL, json={**DATOS})
    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert isinstance(datos["id"], int) and datos["id"] > 0
    assert datos == {
        **DATOS,
        "id": datos["id"],
        "usuario_id": 1,
        "estado": "en_cotizacion",
    }
    with sesion() as db:
        calculo = db.get(Calculo, datos["id"])
        assert calculo is not None
        assert calculo.usuario_id == 1
        assert calculo.estado == "en_cotizacion"


@pytest.mark.parametrize("estado", ["en_cotizacion", "aprobado", "en_curso"])
def test_editar_calculo(api_con_db, estado):
    cliente, sesion = api_con_db
    with sesion.begin() as db:
        original = Calculo(
            id=1, usuario_id=1, nombre="Original", fecha=date(2026, 12, 8), estado=estado
        )
        db.add(original)

    datos = {**DATOS, "nombre": "Portón actualizado", "origen": "importado"}
    respuesta = cliente.put(f"{URL}/1", json=datos)
    assert respuesta.status_code == 200
    assert respuesta.json() == {**datos, "id": 1, "usuario_id": 1, "estado": estado}
    with sesion() as db:
        calculo = db.get(Calculo, 1)
        assert calculo.nombre == datos["nombre"]
        assert calculo.referencia == datos["referencia"]
        assert calculo.origen == datos["origen"]
        assert calculo.fecha == date.fromisoformat(datos["fecha"])
        assert calculo.distancia_km == Decimal(datos["distancia_km"])
        assert calculo.estado == estado


def test_editar_calculo_inexistente_devuelve_404(api_con_db):
    cliente, _ = api_con_db
    respuesta = cliente.put(f"{URL}/99", json=DATOS)
    assert respuesta.status_code == 404


@pytest.mark.parametrize("estado", ["terminado", "rechazado"])
def test_editar_calculo_cerrado_devuelve_409(api_con_db, estado):
    cliente, sesion = api_con_db
    with sesion.begin() as db:
        original = Calculo(
            id=1, usuario_id=1, nombre="Original", fecha=date(2026, 12, 8), estado=estado
        )
        db.add(original)

    respuesta = cliente.put(f"{URL}/1", json=DATOS)
    assert respuesta.status_code == 409
    with sesion() as db:
        assert db.get(Calculo, 1).nombre == "Original"


def test_crear_calculo_queda_a_nombre_del_usuario_de_la_sesion(api_con_db):
    cliente, sesion = api_con_db
    # El dueño sale de la sesión (id=1): no se puede elegir otro desde el body.
    assert cliente.post(URL, json={**DATOS, "usuario_id": 2}).status_code == 422
    respuesta = cliente.post(URL, json=DATOS)
    assert respuesta.status_code == 201
    assert respuesta.json()["usuario_id"] == 1
    with sesion() as db:
        assert db.scalar(select(Calculo.usuario_id)) == 1


@pytest.mark.parametrize("datos_invalidos", [{"nombre": " "}, {"distancia_km": -1}])
def test_crear_calculo_con_datos_invalidos_devuelve_422(api_con_db, datos_invalidos):
    cliente, sesion = api_con_db
    respuesta = cliente.post(URL, json={**DATOS, **datos_invalidos})
    assert respuesta.status_code == 422
    with sesion() as db:
        assert db.scalar(select(func.count(Calculo.id))) == 0
