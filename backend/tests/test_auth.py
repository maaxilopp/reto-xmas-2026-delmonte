import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.api.v1 import auth
from app.api.v1.dependencias import AdministradorActual, UsuarioActual
from app.application import auth as app_auth
from app.core.config import settings
from app.core.seguridad import (
    HASH_FALSO,
    TokenInvalido,
    crear_token,
    hashear_password,
    leer_token,
    verificar_password,
)
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Usuario
from app.infrastructure.db.session import get_db

CEDULA = "12345672"
CLAVE = "clave-de-prueba-1"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
CAMBIAR = "/api/v1/auth/cambiar-password"
CLAVE_NUEVA = "clave-nueva-123"
YO = "/api/v1/yo"
SOLO_ADMIN = "/api/v1/solo-admin"
MENSAJE = "Cédula o contraseña incorrectas"
CLAVE_HASH = hashear_password(CLAVE)  # argon2 es lento a propósito: se calcula una sola vez


@pytest.fixture
def sesion() -> Iterator[sessionmaker]:
    """Postgres en un esquema temporal: no toca las tablas reales."""
    esquema = f"test_auth_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion_dbapi, _registro):
        with conexion_dbapi.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{esquema}"')

    try:
        Base.metadata.create_all(engine)
        sesiones = sessionmaker(engine, expire_on_commit=False)
        with sesiones.begin() as db:
            db.add(Usuario(id=1, nombre="Ana", cedula=CEDULA, password_hash=CLAVE_HASH))
            db.add(
                Usuario(
                    id=2,
                    nombre="Inactivo",
                    cedula="45678905",
                    password_hash=CLAVE_HASH,
                    activo=False,
                )
            )
            db.add(Usuario(id=3, nombre="Sin clave", cedula="19876543", password_hash="!"))
        yield sesiones
    finally:
        engine.dispose()
        with admin.begin() as conexion:
            conexion.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def client(sesion) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")

    @app.get(YO)
    def yo(usuario: UsuarioActual):
        return {"id": usuario.id}

    @app.get(SOLO_ADMIN)
    def solo_admin(usuario: AdministradorActual):
        return {"id": usuario.id}

    def _get_db():
        with sesion() as db:
            yield db

    app.dependency_overrides[get_db] = _get_db
    app_auth._fallos.clear()
    with TestClient(app) as cliente:
        yield cliente
    app_auth._fallos.clear()


def _login(client, cedula=CEDULA, password=CLAVE):
    return client.post(LOGIN, json={"cedula": cedula, "password": password})


def _con(token):
    return {"Authorization": f"Bearer {token}"}


def _token(sub="1", tipo="acceso", clave=None, algoritmo="HS256", **extra):
    datos = {"sub": sub, "tipo": tipo, "exp": datetime.now(UTC) + timedelta(hours=1)} | extra
    datos = {k: v for k, v in datos.items() if v is not None}
    return jwt.encode(datos, clave or settings.jwt_secreto, algorithm=algoritmo)


# --- login ---


def test_login_bien(client):
    r = _login(client)
    assert r.status_code == 200
    datos = r.json()
    assert datos["token_type"] == "bearer"
    assert datos["usuario"] == {
        "id": 1,
        "nombre": "Ana",
        "cedula": CEDULA,
        "es_admin": False,
        "debe_cambiar_password": False,
    }
    assert client.get(YO, headers=_con(datos["access_token"])).json() == {"id": 1}


def test_login_con_puntos_y_guion(client):
    assert _login(client, "1.234.567-2").status_code == 200


def test_login_password_mal(client):
    r = _login(client, password="otra-clave-123")
    assert (r.status_code, r.json()["detail"]) == (401, MENSAJE)


def test_cedula_inexistente_mismo_cuerpo(client):
    mal = _login(client, password="otra-clave-123")
    inexistente = _login(client, "34567891")  # no está en la base
    assert inexistente.status_code == 401
    assert inexistente.json() == mal.json()


def test_cedula_con_la_clave_del_hash_falso_no_entra(client, monkeypatch):
    # Si el usuario no existe, acertar la clave del hash falso no tiene que dejar pasar.
    monkeypatch.setattr(app_auth, "HASH_FALSO", hashear_password("truco-12345"))
    assert _login(client, "34567891", "truco-12345").status_code == 401


@pytest.mark.parametrize("cedula", ["abc", "12345673", "", "١٢٣٤٥٦٧٢"])
def test_cedula_mal_formada_401_sin_base(client, cedula):
    class _BaseProhibida:
        def __getattr__(self, nombre):
            raise AssertionError("no se tendría que tocar la base")

    client.app.dependency_overrides[get_db] = lambda: _BaseProhibida()
    r = _login(client, cedula)
    assert (r.status_code, r.json()["detail"]) == (401, MENSAJE)


def test_inactivo(client):
    assert _login(client, "45678905").status_code == 403
    r = _login(client, "45678905", "otra-clave-123")
    assert r.status_code == 401


def test_hash_invalido_es_clave_incorrecta(client):
    r = _login(client, "19876543", "!")
    assert (r.status_code, r.json()["detail"]) == (401, MENSAJE)
    assert verificar_password("x", "!") is False
    assert verificar_password("x", HASH_FALSO) is False


def test_campos_faltantes_422(client):
    assert client.post(LOGIN, json={"cedula": CEDULA}).status_code == 422
    assert client.post(LOGIN, json={"password": CLAVE}).status_code == 422


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"password": "secreto-que-no-vuelve"},
        {"cedula": CEDULA, "password": "secreto-que-no-vuelve" + "x" * 200},
        {"cedula": CEDULA, "password": ["secreto-que-no-vuelve"]},
        {"cedula": 5, "password": "secreto-que-no-vuelve"},
    ],
)
def test_422_no_devuelve_la_password(client, cuerpo):
    r = client.post(LOGIN, json=cuerpo)
    assert r.status_code == 422
    assert "secreto-que-no-vuelve" not in r.text


def test_password_vacia_422(client):
    assert _login(client, password="").status_code == 422


def test_429_con_retry_after(client):
    for _ in range(5):
        assert _login(client, password="otra-clave-123").status_code == 401
    r = _login(client, password="otra-clave-123")
    assert r.status_code == 429
    assert 1 <= int(r.headers["Retry-After"]) <= 60
    # Aunque ahora la clave sea buena, sigue bloqueada; otra cédula no.
    assert _login(client).status_code == 429
    assert _login(client, "19876543", "!").status_code == 401


def test_429_con_intentos_simultaneos(client):
    with ThreadPoolExecutor(12) as hilos:
        codigos = list(hilos.map(lambda _: _login(client, password="mal").status_code, range(12)))
    assert codigos.count(401) == 5
    assert codigos.count(429) == 7


def test_429_cuenta_la_cedula_normalizada(client):
    for c in ["12345672", "1.234.567-2", "012345672", "1 234 567 2", "12345672"]:
        _login(client, c, "otra-clave-123")
    assert _login(client, "1.234.567-2").status_code == 429


def test_login_bien_resetea_los_fallos(client):
    for _ in range(4):
        _login(client, password="otra-clave-123")
    assert _login(client).status_code == 200
    for _ in range(4):
        _login(client, password="otra-clave-123")
    assert _login(client).status_code == 200


def test_fallos_vencidos_se_limpian(client):
    app_auth._fallos["99999999"] = (5, time.monotonic() - 61)
    app_auth._fallos[CEDULA] = (5, time.monotonic() - 61)
    assert _login(client).status_code == 200
    assert "99999999" not in app_auth._fallos


# --- refresh ---


def test_refresh_bien(client):
    refresh = _login(client).json()["refresh_token"]
    r = client.post(REFRESH, json={"refresh_token": refresh})
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"
    assert client.get(YO, headers=_con(r.json()["access_token"])).status_code == 200


def test_acceso_no_sirve_como_refresh_ni_al_reves(client):
    datos = _login(client).json()
    r = client.post(REFRESH, json={"refresh_token": datos["access_token"]})
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    assert client.get(YO, headers=_con(datos["refresh_token"])).status_code == 401


def test_refresh_de_usuario_desactivado(client, sesion):
    refresh = _login(client).json()["refresh_token"]
    with sesion.begin() as db:
        db.get(Usuario, 1).activo = False
    assert client.post(REFRESH, json={"refresh_token": refresh}).status_code == 401


def test_refresh_basura_y_faltante(client):
    assert client.post(REFRESH, json={"refresh_token": "basura"}).status_code == 401
    assert client.post(REFRESH, json={}).status_code == 422


# --- token en endpoints protegidos ---


def test_sin_header(client):
    r = client.get(YO)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


def test_require_admin_rechaza_usuario_comun_y_acepta_admin(client, sesion):
    token_comun = _login(client).json()["access_token"]
    r = client.get(SOLO_ADMIN, headers=_con(token_comun))
    assert (r.status_code, r.json()["detail"]) == (403, "Solo el administrador puede hacer esto")

    with sesion.begin() as db:
        db.get(Usuario, 1).es_admin = True
    token_admin = _login(client).json()["access_token"]
    r = client.get(SOLO_ADMIN, headers=_con(token_admin))
    assert (r.status_code, r.json()) == (200, {"id": 1})

    r = client.get(SOLO_ADMIN)
    assert r.status_code == 401


@pytest.mark.parametrize("header", ["Basic abc", "Bearer", "Bearer basura", "token"])
def test_header_raro(client, header):
    r = client.get(YO, headers={"Authorization": header})
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


def test_token_vencido(client):
    vencido = _token(exp=datetime.now(UTC) - timedelta(seconds=5))
    assert client.get(YO, headers=_con(vencido)).status_code == 401


def test_firmado_con_otra_clave(client):
    assert client.get(YO, headers=_con(_token(clave="otra-clave-" + "x" * 40))).status_code == 401


def test_alg_none(client):
    sin_firma = jwt.encode({"sub": "1", "tipo": "acceso"}, None, algorithm="none")
    assert client.get(YO, headers=_con(sin_firma)).status_code == 401


def test_sin_exp(client):
    sin_exp = jwt.encode({"sub": "1", "tipo": "acceso"}, settings.jwt_secreto, algorithm="HS256")
    assert client.get(YO, headers=_con(sin_exp)).status_code == 401


def test_usuario_desactivado_despues_de_emitir(client, sesion):
    acceso = _login(client).json()["access_token"]
    assert client.get(YO, headers=_con(acceso)).status_code == 200
    with sesion.begin() as db:
        db.get(Usuario, 1).activo = False
    assert client.get(YO, headers=_con(acceso)).status_code == 401


def test_usuario_borrado_despues_de_emitir(client, sesion):
    acceso = _login(client).json()["access_token"]
    with sesion.begin() as db:
        db.delete(db.get(Usuario, 1))
    assert client.get(YO, headers=_con(acceso)).status_code == 401


# --- tokens (unidad) ---


def test_token_ida_y_vuelta():
    assert leer_token(crear_token(7, "acceso", 3), "acceso") == (7, 3)
    with pytest.raises(TokenInvalido):
        leer_token(crear_token(7, "acceso"), "refresh")


@pytest.mark.parametrize("sub", ["0", "-1", "abc", "1.5", "٣", "2147483648", "9" * 5000, "", " 1"])
def test_sub_invalido(sub):
    with pytest.raises(TokenInvalido):
        leer_token(_token(sub=sub), "acceso")


def test_sub_maximo_de_integer():
    assert leer_token(_token(sub="2147483647"), "acceso") == (2147483647, None)


@pytest.mark.parametrize("faltante", ["sub", "tipo"])
def test_claims_obligatorios(faltante):
    with pytest.raises(TokenInvalido):
        leer_token(_token(**{faltante: None}), "acceso")


def test_sub_no_texto():
    with pytest.raises(TokenInvalido):
        leer_token(_token(sub=1), "acceso")


# --- cambiar la contraseña propia (#102) ---


def _cambiar(client, token, actual=CLAVE, nueva=CLAVE_NUEVA):
    datos = {"password_actual": actual, "password_nueva": nueva}
    return client.post(CAMBIAR, json=datos, headers=_con(token))


def _clave_guardada(sesion) -> str:
    with sesion() as db:
        return db.get(Usuario, 1).password_hash


def test_cambiar_password_y_entrar_con_la_nueva(client, sesion):
    token = _login(client).json()["access_token"]

    r = _cambiar(client, token)
    assert r.status_code == 204
    assert r.content == b""

    assert _login(client).status_code == 401
    nuevo = _login(client, password=CLAVE_NUEVA)
    assert nuevo.status_code == 200
    assert nuevo.json()["usuario"]["debe_cambiar_password"] is False
    assert client.get(YO, headers=_con(nuevo.json()["access_token"])).json() == {"id": 1}
    # El token de antes del cambio sigue sirviendo (los tokens no se invalidan en este proyecto).
    assert client.get(YO, headers=_con(token)).status_code == 200


def test_cambiar_password_con_la_actual_incorrecta_es_401(client, sesion):
    token = _login(client).json()["access_token"]
    antes = _clave_guardada(sesion)

    r = _cambiar(client, token, actual="otra-clave-1")
    assert r.status_code == 401
    assert r.json()["detail"] == "La contraseña actual es incorrecta"
    assert _clave_guardada(sesion) == antes


@pytest.mark.parametrize(
    "nueva",
    ["corta-7", "x" * 129, CLAVE],
    ids=["menos-de-8", "mas-de-128", "igual-a-la-actual"],
)
def test_cambiar_password_nueva_invalida_es_422_sin_devolver_las_claves(client, sesion, nueva):
    token = _login(client).json()["access_token"]
    antes = _clave_guardada(sesion)

    r = _cambiar(client, token, nueva=nueva)
    assert r.status_code == 422
    assert CLAVE not in r.text
    assert nueva not in r.text
    assert all(set(e) <= {"type", "loc", "msg"} for e in r.json()["detail"])
    assert _clave_guardada(sesion) == antes


def test_cambiar_password_sin_token_es_401(client):
    datos = {"password_actual": CLAVE, "password_nueva": CLAVE_NUEVA}
    r = client.post(CAMBIAR, json=datos)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    # El refresh no sirve como token de acceso.
    refresh = _login(client).json()["refresh_token"]
    assert client.post(CAMBIAR, json=datos, headers=_con(refresh)).status_code == 401


def test_cambiar_password_limita_los_intentos_con_la_actual_incorrecta(client):
    token = _login(client).json()["access_token"]
    for _ in range(app_auth.MAX_FALLOS):
        assert _cambiar(client, token, actual="otra-clave-1").status_code == 401
    r = _cambiar(client, token)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1


# --- /me y logout real ---


def _refrescar(client, refresh):
    return client.post(REFRESH, json={"refresh_token": refresh})


def test_me(client):
    token = _login(client).json()["access_token"]
    r = client.get(ME, headers=_con(token))
    assert r.status_code == 200
    assert r.json() == {
        "id": 1,
        "nombre": "Ana",
        "cedula": CEDULA,
        "es_admin": False,
        "debe_cambiar_password": False,
    }


def test_me_sin_token_401(client):
    assert client.get(ME).status_code == 401


def test_logout_invalida_los_refresh_y_se_puede_volver_a_entrar(client):
    datos = _login(client).json()
    r = client.post(LOGOUT, headers=_con(datos["access_token"]))
    assert r.status_code == 204
    assert r.content == b""
    assert _refrescar(client, datos["refresh_token"]).status_code == 401
    assert _refrescar(client, _login(client).json()["refresh_token"]).status_code == 200


def test_logout_sin_token_401(client):
    assert client.post(LOGOUT).status_code == 401


def test_cambiar_password_invalida_los_refresh_viejos(client):
    datos = _login(client).json()
    assert _cambiar(client, datos["access_token"]).status_code == 204
    assert _refrescar(client, datos["refresh_token"]).status_code == 401
    assert (
        _refrescar(client, _login(client, password=CLAVE_NUEVA).json()["refresh_token"]).status_code
        == 200
    )


def test_refresh_sin_tv_401(client):
    assert _refrescar(client, _token(tipo="refresh")).status_code == 401
