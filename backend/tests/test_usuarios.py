import pytest

from app.api.v1.dependencias import get_current_user
from app.application import auth
from app.core.seguridad import hashear_password, verificar_password
from app.infrastructure.db.models import Usuario
from app.main import app

URL = "/api/v1/usuarios"
CEDULA = "12345672"


@pytest.fixture(autouse=True)
def limpiar_bloqueos():
    auth._fallos.clear()
    yield
    auth._fallos.clear()


def _administrador():
    return Usuario(id=1, nombre="Usuario Demo", cedula=CEDULA, es_admin=True)


def _usuario_comun():
    return Usuario(id=2, nombre="Ana", cedula="45678905", es_admin=False)


def _usar_usuario(usuario):
    app.dependency_overrides[get_current_user] = lambda: usuario


def _crear(client, cedula="45678905", nombre="Ana"):
    return client.post(URL, json={"cedula": cedula, "nombre": nombre})


def test_listar_pagina_y_no_exponer_hash(client, sesiones):
    _usar_usuario(_administrador())
    with sesiones.begin() as db:
        db.add_all(
            [
                Usuario(nombre="Ana", cedula="45678905", password_hash="hash-ana"),
                Usuario(
                    nombre="Luis",
                    cedula="19876543",
                    password_hash="hash-luis",
                    activo=False,
                    es_admin=True,
                ),
            ]
        )

    r = client.get(URL, params={"page": 2, "size": 1})
    assert r.status_code == 200
    assert r.json() == {
        "items": [
            {
                "id": 2,
                "nombre": "Luis",
                "cedula": "19876543",
                "activo": False,
                "es_admin": True,
            }
        ],
        "total": 2,
        "page": 2,
        "size": 1,
    }
    assert "password_hash" not in r.text


def test_crear_usuario_y_login_con_password_temporal(client, sesiones):
    _usar_usuario(_administrador())
    r = _crear(client)
    assert r.status_code == 201, r.text
    datos = r.json()
    temporal = datos["password_temporal"]
    assert len(temporal) == 12
    assert datos["cedula"] == "45678905"
    assert datos["activo"] is True and datos["es_admin"] is False
    assert "password_hash" not in r.text

    with sesiones() as db:
        usuario = db.get(Usuario, datos["id"])
        assert usuario.debe_cambiar_password is True
        assert usuario.password_hash != temporal
        assert verificar_password(temporal, usuario.password_hash)

    login = client.post("/api/v1/auth/login", json={"cedula": "45678905", "password": temporal})
    assert login.status_code == 200
    assert login.json()["usuario"]["debe_cambiar_password"] is True


def test_duplicado_y_cedula_invalida(client, sesiones):
    _usar_usuario(_administrador())
    with sesiones.begin() as db:
        db.add(Usuario(nombre="Ana", cedula="45678905", password_hash="hash"))
    assert _crear(client).status_code == 409
    assert _crear(client, cedula="12345678").status_code == 422


def test_cambiar_estado_y_proteger_autodesactivacion(client, sesiones):
    _usar_usuario(_administrador())
    with sesiones.begin() as db:
        db.add_all(
            [
                Usuario(
                    id=1, nombre="Usuario Demo", cedula=CEDULA, password_hash="hash", es_admin=True
                ),
                Usuario(
                    id=2,
                    nombre="Ana",
                    cedula="45678905",
                    password_hash=hashear_password("clave-larga-1"),
                ),
            ]
        )
    r = client.patch(f"{URL}/2", json={"activo": False})
    assert r.status_code == 200 and r.json()["activo"] is False
    login = client.post(
        "/api/v1/auth/login", json={"cedula": "45678905", "password": "clave-larga-1"}
    )
    assert login.status_code == 403

    r = client.patch(f"{URL}/1", json={"activo": False})
    assert r.status_code == 409
    assert client.patch(f"{URL}/999", json={"activo": True}).status_code == 404
    assert client.patch(f"{URL}/2", json={"activo": "no"}).status_code == 422


def test_restablecer_password_limpia_bloqueo(client, sesiones):
    _usar_usuario(_administrador())
    with sesiones.begin() as db:
        db.add(Usuario(id=2, nombre="Ana", cedula="45678905", password_hash="hash"))
    auth._fallos["45678905"] = (5, 0)

    r = client.post(f"{URL}/2/nueva-password")
    assert r.status_code == 200, r.text
    temporal = r.json()["password_temporal"]
    assert len(temporal) == 12
    assert "45678905" not in auth._fallos
    with sesiones() as db:
        usuario = db.get(Usuario, 2)
        assert usuario.debe_cambiar_password is True
        assert verificar_password(temporal, usuario.password_hash)
    assert client.post(f"{URL}/999/nueva-password").status_code == 404


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", URL, {}),
        ("post", URL, {"json": {"cedula": "45678905", "nombre": "Ana"}}),
        ("patch", f"{URL}/2", {"json": {"activo": False}}),
        ("post", f"{URL}/2/nueva-password", {}),
    ],
)
def test_endpoints_rechazan_usuario_comun(client, method, path, kwargs):
    _usar_usuario(_usuario_comun())
    r = getattr(client, method)(path, **kwargs)
    assert r.status_code == 403


@pytest.mark.sin_sesion
@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", URL, {}),
        ("post", URL, {"json": {"cedula": "45678905", "nombre": "Ana"}}),
        ("patch", f"{URL}/2", {"json": {"activo": False}}),
        ("post", f"{URL}/2/nueva-password", {}),
    ],
)
def test_endpoints_rechazan_sin_token(client, method, path, kwargs):
    r = getattr(client, method)(path, **kwargs)
    assert r.status_code == 401
