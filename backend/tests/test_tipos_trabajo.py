import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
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
    with engine.begin() as con:
        # Item real usa ARRAY/JSONB (solo Postgres); para "en uso" alcanza con la FK.
        con.execute(text("CREATE TABLE item (id INTEGER PRIMARY KEY, tipo_trabajo_id INTEGER)"))
    sesion = sessionmaker(engine, autoflush=False, expire_on_commit=False)

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    try:
        with TestClient(app) as cliente:
            yield cliente, engine
    finally:
        engine.dispose()


def crear(cliente, codigo="porton", nombre="Portón"):
    r = cliente.post(URL, json={"codigo": codigo, "nombre": nombre})
    assert r.status_code == 201, r.text
    return r.json()


def test_crear_y_consultar(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)
    assert tipo == {
        "id": tipo["id"],
        "codigo": "porton",
        "nombre": "Portón",
        "activo": True,
        "subcategorias": [],
    }
    assert cliente.get(f"{URL}/{tipo['id']}").json() == tipo
    assert cliente.get(URL).json() == [tipo]


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"codigo": "porton"},
        {"codigo": "porton", "nombre": "   "},
        {"codigo": "Portón", "nombre": "Portón"},
        {"codigo": "", "nombre": "Portón"},
        {"nombre": "Portón"},
    ],
)
def test_nombre_y_codigo_obligatorios(api_con_db, cuerpo):
    cliente, _ = api_con_db
    assert cliente.post(URL, json=cuerpo).status_code == 422


def test_codigo_o_nombre_repetido_da_409(api_con_db):
    cliente, _ = api_con_db
    crear(cliente)
    assert cliente.post(URL, json={"codigo": "porton", "nombre": "Otro"}).status_code == 409
    assert cliente.post(URL, json={"codigo": "otro", "nombre": "Portón"}).status_code == 409


def test_modificar_nombre_y_reactivar(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)
    cliente.post(f"{URL}/{tipo['id']}/desactivar")

    r = cliente.put(f"{URL}/{tipo['id']}", json={"nombre": "Portón corredizo", "activo": True})

    assert r.status_code == 200
    assert r.json() == {**tipo, "nombre": "Portón corredizo"}


def test_no_se_modifica_el_codigo(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)
    r = cliente.put(f"{URL}/{tipo['id']}", json={"codigo": "otro", "nombre": "Portón"})
    assert r.status_code == 422


def test_renombrar_a_nombre_ocupado_da_409(api_con_db):
    cliente, _ = api_con_db
    crear(cliente)
    puerta = crear(cliente, "puerta", "Puerta")
    assert cliente.put(f"{URL}/{puerta['id']}", json={"nombre": "Portón"}).status_code == 409


def test_desactivar_lo_saca_del_listado(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)

    r = cliente.post(f"{URL}/{tipo['id']}/desactivar")

    assert r.status_code == 200 and r.json()["activo"] is False
    assert cliente.get(URL).json() == []
    assert len(cliente.get(URL, params={"incluir_inactivos": True}).json()) == 1


def test_eliminar_tipo_sin_uso(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)
    assert cliente.delete(f"{URL}/{tipo['id']}").status_code == 204
    assert cliente.get(f"{URL}/{tipo['id']}").status_code == 404


def test_no_se_elimina_un_tipo_usado_en_calculos(api_con_db):
    cliente, engine = api_con_db
    tipo = crear(cliente)
    with engine.begin() as con:
        con.execute(text("INSERT INTO item VALUES (1, :t)"), {"t": tipo["id"]})

    assert cliente.delete(f"{URL}/{tipo['id']}").status_code == 409
    assert cliente.get(f"{URL}/{tipo['id']}").status_code == 200


def test_tipo_inexistente_da_404(api_con_db):
    cliente, _ = api_con_db
    assert cliente.get(f"{URL}/99").status_code == 404
    assert cliente.put(f"{URL}/99", json={"nombre": "x"}).status_code == 404
    assert cliente.post(f"{URL}/99/desactivar").status_code == 404
    assert cliente.delete(f"{URL}/99").status_code == 404


def test_renombrar_no_reactiva_un_tipo_desactivado(api_con_db):
    cliente, _ = api_con_db
    tipo = crear(cliente)
    cliente.post(f"{URL}/{tipo['id']}/desactivar")
    r = cliente.put(f"{URL}/{tipo['id']}", json={"nombre": "Portón nuevo"})
    assert r.status_code == 200 and r.json()["activo"] is False


def test_entradas_que_darian_500_dan_422(api_con_db):
    cliente, _ = api_con_db
    assert cliente.post(URL, json={"codigo": "x", "nombre": "a\x00b"}).status_code == 422
    assert cliente.post(URL, json={"codigo": "x", "nombre": "n" * 81}).status_code == 422
    assert cliente.post(URL, json={"codigo": "x" * 31, "nombre": "n"}).status_code == 422
    assert cliente.get(f"{URL}/{2**31}").status_code == 422


def test_los_tipos_iniciales_son_las_claves_de_caracteristicas():
    import importlib.util
    from pathlib import Path

    from app.domain.valores import CARACTERISTICAS_POR_TIPO

    ruta = next(Path("alembic/versions").glob("7a1c3e9d2f40_*.py"))
    spec = importlib.util.spec_from_file_location("seed_tipos", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    assert set(modulo.TIPOS) == set(CARACTERISTICAS_POR_TIPO)
    assert len(modulo.TIPOS) == 16
