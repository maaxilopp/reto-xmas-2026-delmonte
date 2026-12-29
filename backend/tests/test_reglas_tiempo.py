import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.infrastructure.db.models import ReglaTiempo, Tarea
from app.infrastructure.db.session import get_db
from app.main import app


def _crear_esquema() -> str:
    """Un esquema temporal por test: no toca las tablas reales y usa las mismas CHECK."""
    esquema = f"test_reglas_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'CREATE SCHEMA "{esquema}"'))
    admin.dispose()
    return esquema


def _borrar_esquema(esquema: str) -> None:
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
    admin.dispose()


@pytest.fixture()
def client() -> Iterator[TestClient]:
    esquema = _crear_esquema()
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion_dbapi, _registro):
        cursor = conexion_dbapi.cursor()
        cursor.execute(f'SET search_path TO "{esquema}"')
        cursor.close()

    Tarea.__table__.create(engine)
    ReglaTiempo.__table__.create(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with TestingSession() as db:
        db.add_all(
            [
                Tarea(id=1, nombre="corte", rubro="taller"),
                Tarea(id=2, nombre="soldadura", rubro="taller"),
            ]
        )
        db.commit()

    def override_get_db() -> Iterator[Session]:
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        _borrar_esquema(esquema)


def _nueva_regla(**cambios):
    body = {
        "tarea_id": 1,
        "se_cuenta_por": "n_cortes",
        "condicion": "proceso_soldadura=mig",
        "preparacion_min": 10,
        "min_oficial": 2.5,
    }
    body.update(cambios)
    return body


def test_listar_reglas_vacio(client: TestClient):
    r = client.get("/api/v1/reglas-tiempo")
    assert r.status_code == 200
    assert r.json() == []


def test_crear_regla(client: TestClient):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla())
    assert r.status_code == 201
    data = r.json()
    assert data["id"] == 1
    assert data["tarea_id"] == 1
    assert data["tarea_nombre"] == "corte"
    assert data["se_cuenta_por"] == "n_cortes"
    assert data["condicion"] == "proceso_soldadura=mig"
    assert data["preparacion_min"] == 10
    assert data["min_oficial"] == 2.5
    assert data["min_medio_oficial"] == 0
    assert data["min_peon"] == 0
    assert data["activa"] is True
    assert data["estado_medicion"] == "a validar"


def test_crear_regla_sin_condicion_se_aplica_siempre(client: TestClient):
    for condicion in (None, "", "   "):
        r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(condicion=condicion))
        assert r.status_code == 201
        assert r.json()["condicion"] is None


def test_crear_regla_condicion_invalida_422(client: TestClient):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(condicion="Caño hueco"))
    assert r.status_code == 422


@pytest.mark.parametrize("campo", ["cortes", "puntos de unión", "distancia y peso", ""])
def test_crear_regla_campo_no_calculable_422(client: TestClient, campo: str):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(se_cuenta_por=campo))
    assert r.status_code == 422


def test_crear_regla_tarea_inexistente_422(client: TestClient):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(tarea_id=999))
    assert r.status_code == 422


def test_crear_regla_preparacion_negativa_422(client: TestClient):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(preparacion_min=-1))
    assert r.status_code == 422


def test_crear_regla_minutos_negativos_422(client: TestClient):
    r = client.post("/api/v1/reglas-tiempo", json=_nueva_regla(min_oficial=-0.5))
    assert r.status_code == 422


def test_patch_modifica_y_desactiva(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(
        f"/api/v1/reglas-tiempo/{creada['id']}",
        json={"activa": False, "preparacion_min": 20, "se_cuenta_por": "uniones"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["activa"] is False
    assert data["preparacion_min"] == 20
    assert data["se_cuenta_por"] == "uniones"
    assert data["tarea_id"] == 1


def test_patch_solo_cambia_los_minutos_enviados(client: TestClient):
    creada = client.post(
        "/api/v1/reglas-tiempo",
        json=_nueva_regla(min_oficial=5, min_medio_oficial=3, min_peon=2),
    ).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"min_peon": 4})
    assert r.status_code == 200
    data = r.json()
    assert data["min_oficial"] == 5
    assert data["min_medio_oficial"] == 3
    assert data["min_peon"] == 4


def test_patch_inexistente_404(client: TestClient):
    r = client.patch("/api/v1/reglas-tiempo/999", json={"activa": False})
    assert r.status_code == 404


def test_patch_tarea_inexistente_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"tarea_id": 999})
    assert r.status_code == 422


def test_patch_condicion_invalida_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"condicion": "Caño hueco"})
    assert r.status_code == 422


def test_patch_campo_no_calculable_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"se_cuenta_por": "cortes"})
    assert r.status_code == 422


def test_patch_condicion_vacia_la_borra(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"condicion": ""})
    assert r.status_code == 200
    assert r.json()["condicion"] is None


def test_patch_condicion_null_la_borra(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"condicion": None})
    assert r.status_code == 200
    assert r.json()["condicion"] is None


def test_patch_campo_null_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"preparacion_min": None})
    assert r.status_code == 422


def test_patch_preparacion_negativa_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"preparacion_min": -5})
    assert r.status_code == 422


def test_patch_minutos_negativos_422(client: TestClient):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json={"min_peon": -1})
    assert r.status_code == 422


def test_get_devuelve_reglas_creadas(client: TestClient):
    client.post("/api/v1/reglas-tiempo", json=_nueva_regla())
    client.post("/api/v1/reglas-tiempo", json=_nueva_regla(tarea_id=2))
    r = client.get("/api/v1/reglas-tiempo")
    assert r.status_code == 200
    assert [regla["tarea_id"] for regla in r.json()] == [1, 2]


@pytest.mark.parametrize(
    "cambios",
    [
        {"min_oficial": 100_000_000},
        {"tarea_id": 2_147_483_648},
        {"estado_medicion": "x" * 31},
        {"estado_medicion": "a\x00b"},
    ],
)
def test_valores_que_no_entran_en_la_base_422(client: TestClient, cambios: dict):
    creada = client.post("/api/v1/reglas-tiempo", json=_nueva_regla()).json()
    assert client.post("/api/v1/reglas-tiempo", json=_nueva_regla(**cambios)).status_code == 422
    r = client.patch(f"/api/v1/reglas-tiempo/{creada['id']}", json=cambios)
    assert r.status_code == 422


def test_patch_id_enorme_422(client: TestClient):
    r = client.patch("/api/v1/reglas-tiempo/2147483648", json={"activa": False})
    assert r.status_code == 422
