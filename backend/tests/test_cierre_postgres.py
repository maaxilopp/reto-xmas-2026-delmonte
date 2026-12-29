"""Cerrar un cálculo de punta a punta contra Postgres (esquema temporal)."""

import uuid
from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1 import calculos_historicos as historicos
from app.api.v1 import cierre as api
from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    RegistroHoras,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app

TOKEN = {"Authorization": "Bearer token-del-usuario"}
TAREA = {"regla_id": 1, "horas_por_rol": {"oficial": 3}, "horas_min": 3, "horas_max": 3}


def respuesta_del_core(payload):  # la respuesta del Core para los ítems pedidos
    return {
        "items": [{"id": i["id"], "detalle": [TAREA]} for i in payload["items"]],
        "calculo": {"detalle": []},
    }


def _calculo(id, estado="en_curso"):
    return Calculo(id=id, usuario_id=1, nombre=f"Obra {id}", fecha=date(2026, 12, 1), estado=estado)


def _horas(item_id, nro, horas, rol_id=None):
    return RegistroHoras(
        item_id=item_id, nro_registro=nro, rol_id=rol_id, horas=horas, fecha=date(2026, 12, 2)
    )


@pytest.fixture
def db_y_cliente(monkeypatch):
    def core_caido(*_):
        raise httpx.ConnectError("Core no disponible")

    monkeypatch.setattr(api, "pedir_al_core", core_caido)
    esquema = f"test_cierre_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion, _):
        with conexion.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{esquema}"')

    try:
        Base.metadata.create_all(engine)
        sesiones = sessionmaker(engine, expire_on_commit=False)
        with sesiones.begin() as db:
            db.add_all(
                [
                    Usuario(id=1, nombre="Ana", cedula="12345672", password_hash="x"),
                    Rol(id=1, nombre="oficial"),
                    Rol(id=3, nombre="peon"),
                    Tarea(id=7, nombre="soldadura", rubro="taller"),
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                ]
            )
            db.flush()
            db.add(ReglaTiempo(id=1, tarea_id=7, se_cuenta_por="unidad", min_oficial=1))
            db.add_all([_calculo(1), _calculo(2), _calculo(3), _calculo(4, "terminado")])
            db.flush()
            db.add_all(
                Item(id=i, calculo_id=c, nro_item=1, tipo_trabajo_id=1, nombre="P")
                for i, c in ((1, 1), (2, 2), (3, 3), (4, 4))
            )
            db.flush()
            # Cálculo 1: estimado 12 (ajustado, sugerido 10) de oficial + 8 de peón = 20 h.
            db.add(
                Estimacion(
                    id=1,
                    calculo_id=1,
                    margen_error_pct=10,
                    version_reglas="v1",
                    total_horas=20,
                    es_definitiva=True,
                )
            )
            db.flush()
            db.add_all(
                [
                    DetalleEstimacion(
                        estimacion_id=1,
                        item_id=1,
                        tarea_id=7,
                        rol_id=1,
                        horas_reglas=10,
                        horas_sugeridas=10,
                        horas_ajustadas=12,
                        motivo_ajuste="obra grande",
                    ),
                    DetalleEstimacion(
                        estimacion_id=1,
                        item_id=1,
                        tarea_id=7,
                        rol_id=3,
                        horas_reglas=8,
                        horas_sugeridas=8,
                    ),
                ]
            )
            # Reales: oficial 10 + 5, sin rol 10 = 25 h.
            db.add_all([_horas(1, 1, 10, 1), _horas(1, 2, 5, 1), _horas(1, 3, 10)])
            db.flush()
            db.execute(text("SELECT setval(pg_get_serial_sequence('estimacion', 'id'), 100)"))
            # Cálculo 3: horas reales pero ninguna estimación.
            db.add(_horas(3, 1, 4, 1))

        def _get_db():
            with sesiones() as db:
                yield db

        app.dependency_overrides[get_db] = _get_db
        yield sesiones, TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA "{esquema}" CASCADE'))
        admin.dispose()


def test_cierra_y_calcula_desvios(db_y_cliente):
    sesiones, client = db_y_cliente

    r = client.post("/api/v1/calculos/1/realizar", headers=TOKEN)

    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["estado"] == "terminado"
    total = cuerpo["total"]
    assert [Decimal(total[k]) for k in ("horas_estimadas", "horas_reales", "desvio_horas")] == [
        20,
        25,
        5,
    ]
    assert total["desvio_pct"] == "25.00"
    roles = cuerpo["items"][0]["por_rol"]
    assert [
        (r["rol"], Decimal(r["horas_estimadas"]), Decimal(r["horas_reales"]), r["desvio_pct"])
        for r in roles
    ] == [
        ("oficial", 12, 15, "25.00"),
        ("peon", 8, 0, "-100.00"),
        ("Sin rol", 0, 10, None),
    ]
    assert cuerpo["estimacion_retroactiva"] == "pendiente"  # el Core está caído: cierra igual
    with sesiones() as db:
        assert db.get(Calculo, 1).estado == "terminado"
        assert db.scalars(select(Estimacion).where(Estimacion.tipo == "retroactiva")).all() == []


def test_al_cerrar_guarda_la_retroactiva_y_el_desvio_sigue_contra_la_original(
    db_y_cliente, monkeypatch
):
    sesiones, client = db_y_cliente
    pedidos = []
    monkeypatch.setattr(
        api, "pedir_al_core", lambda p, token: pedidos.append(token) or respuesta_del_core(p)
    )

    cuerpo = client.post("/api/v1/calculos/1/realizar", headers=TOKEN).json()

    assert pedidos == ["token-del-usuario"]
    assert cuerpo["estimacion_retroactiva"] == "generada"
    assert cuerpo["total"]["horas_estimadas"] == "20.00"  # la original, no la retroactiva
    assert cuerpo["estimacion_id"] == 1
    with sesiones() as db:
        retro = db.scalars(select(Estimacion).where(Estimacion.tipo == "retroactiva")).one()
        assert (retro.id, retro.margen_error_pct, retro.total_horas) == (
            cuerpo["estimacion_retroactiva_id"],
            0,
            3,
        )


def test_no_se_cierra_dos_veces(db_y_cliente):
    _, client = db_y_cliente
    assert client.post("/api/v1/calculos/1/realizar", headers=TOKEN).status_code == 200
    assert client.post("/api/v1/calculos/1/realizar", headers=TOKEN).status_code == 409
    assert client.post("/api/v1/calculos/4/realizar", headers=TOKEN).status_code == 409


def test_sin_horas_reales_es_409_y_no_cambia_el_estado(db_y_cliente):
    sesiones, client = db_y_cliente
    r = client.post("/api/v1/calculos/2/realizar", headers=TOKEN)
    assert r.status_code == 409
    assert "horas reales" in r.json()["detail"]
    with sesiones() as db:
        assert db.get(Calculo, 2).estado == "en_curso"


def test_sin_estimacion_es_409(db_y_cliente):
    _, client = db_y_cliente
    assert client.post("/api/v1/calculos/3/realizar", headers=TOKEN).status_code == 409


def test_calculo_inexistente_es_404(db_y_cliente):
    _, client = db_y_cliente
    assert client.post("/api/v1/calculos/999/realizar", headers=TOKEN).status_code == 404


def test_el_reintento_sirve_para_un_calculo_cerrado_con_core_caido(db_y_cliente, monkeypatch):
    sesiones, client = db_y_cliente
    assert (
        client.post("/api/v1/calculos/1/realizar", headers=TOKEN).json()["estimacion_retroactiva"]
        == "pendiente"
    )
    monkeypatch.setattr(historicos, "pedir_al_core", lambda p, token: respuesta_del_core(p))

    url = "/api/v1/calculos/historicos/1/estimar"
    assert client.post(url, headers=TOKEN).json()["estimacion_retroactiva"] == "generada"
    assert client.post(url, headers=TOKEN).status_code == 409
