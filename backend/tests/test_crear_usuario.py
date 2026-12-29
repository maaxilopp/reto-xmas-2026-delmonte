import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app import crear_usuario
from app.application import auth
from app.core.config import settings
from app.core.seguridad import verificar_password
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Usuario

CEDULA = "12345672"


@pytest.fixture
def sesion(monkeypatch) -> Iterator[sessionmaker]:
    """Postgres en un esquema temporal: no toca las tablas reales."""
    esquema = f"test_usuario_{uuid.uuid4().hex[:12]}"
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
        monkeypatch.setattr(crear_usuario, "SessionLocal", sesiones)
        auth._fallos.clear()
        yield sesiones
    finally:
        engine.dispose()
        with admin.begin() as conexion:
            conexion.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
        admin.dispose()


def _teclear(monkeypatch, cedula, nombre, *claves, es_admin="n"):
    respuestas = iter([cedula, nombre, es_admin])
    claves = iter(claves)
    monkeypatch.setattr("builtins.input", lambda _msg="": next(respuestas))
    monkeypatch.setattr(crear_usuario, "getpass", lambda _msg="": next(claves))


def _usuario(sesion):
    with sesion() as db:
        return db.scalar(select(Usuario).where(Usuario.cedula == CEDULA))


def test_crea_usuario_y_puede_entrar(sesion, monkeypatch, capsys):
    _teclear(monkeypatch, "1.234.567-2", "Ana", "clave-larga-1", "clave-larga-1")
    crear_usuario.main()
    assert "creado" in capsys.readouterr().out
    usuario = _usuario(sesion)
    assert usuario.nombre == "Ana" and usuario.activo
    assert usuario.es_admin is False
    assert verificar_password("clave-larga-1", usuario.password_hash)
    with sesion() as db:
        assert auth.iniciar_sesion(db, CEDULA, "clave-larga-1")[0].id == usuario.id


def test_crea_administrador_si_responde_s(sesion, monkeypatch):
    _teclear(
        monkeypatch,
        CEDULA,
        "Usuario Demo",
        "clave-larga-1",
        "clave-larga-1",
        es_admin="s",
    )
    crear_usuario.main()
    assert _usuario(sesion).es_admin is True


def test_cedula_existente_cambia_clave_y_reactiva(sesion, monkeypatch, capsys):
    # El usuario demo: sin contraseña usable y, acá, además desactivado.
    with sesion.begin() as db:
        db.add(Usuario(nombre="Usuario demo", cedula=CEDULA, password_hash="!", activo=False))
    _teclear(monkeypatch, CEDULA, "no se pide", "otra-clave-22", "otra-clave-22")
    crear_usuario.main()
    assert "Ya existía" in capsys.readouterr().out
    usuario = _usuario(sesion)
    assert usuario.nombre == "Usuario demo" and usuario.activo
    assert verificar_password("otra-clave-22", usuario.password_hash)
    with sesion() as db:
        assert auth.iniciar_sesion(db, CEDULA, "otra-clave-22")[0].id == usuario.id


@pytest.mark.parametrize(
    "cedula, nombre, claves",
    [
        ("12345673", "Ana", ("clave-larga-1", "clave-larga-1")),  # verificador mal
        (CEDULA, "Ana", ("corta", "corta")),  # menos de 8
        (CEDULA, "Ana", ("a" * 129, "a" * 129)),  # más de 128
        (CEDULA, "Ana", ("clave-larga-1", "clave-larga-2")),  # no coinciden
        (CEDULA, "", ("clave-larga-1", "clave-larga-1")),  # sin nombre
    ],
)
def test_datos_malos_no_guardan_nada(sesion, monkeypatch, cedula, nombre, claves):
    _teclear(monkeypatch, cedula, nombre, *claves)
    with pytest.raises(SystemExit):
        crear_usuario.main()
    assert _usuario(sesion) is None


def test_no_recibe_la_clave_por_argumento():
    import inspect

    assert not inspect.signature(crear_usuario.main).parameters
