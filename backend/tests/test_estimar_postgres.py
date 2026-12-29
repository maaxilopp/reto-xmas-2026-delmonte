"""Estimar de punta a punta contra Postgres (esquema temporal), con el Core simulado."""

import uuid
from copy import deepcopy
from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1 import estimar as api
from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app

TOKEN = {"Authorization": "Bearer token-del-usuario"}
SOLDADURA = {
    "regla_id": 1,
    "tarea": "soldadura",
    "horas": 14,
    "horas_por_rol": {"oficial": 10, "medio_oficial": 0, "peon": 4},
    "horas_min": 12,
    "horas_max": 21,
    "tiempo_preparacion_min": 30.0,
    "cantidad": 8.0,
    "minutos_por_unidad": 5.0,
    "factor_complejidad": 1.0,
}
TRASLADO = {
    "regla_id": 2,
    "tarea": "traslado",
    "horas": 6,
    "horas_por_rol": {"oficial": 6},
    "horas_min": 6,
    "horas_max": 6,
}
# Obra de 3 ítems: el traslado (6 h) se calcula una vez y se reparte entre los 3.
RESPUESTA = {
    "items": [
        {
            "id": i,
            "parcial": i == 3,
            "detalle": [SOLDADURA],
            "sin_calcular": [{"tarea": "pintura", "motivo": "falta superficie"}] if i == 3 else [],
            "no_aplica": [],
            "traslado_asignado": {"horas": 2},
        }
        for i in (1, 2, 3)
    ],
    "calculo": {"detalle": [TRASLADO], "sin_calcular": []},
}


@pytest.fixture
def db_y_cliente():
    esquema = f"test_estimar_{uuid.uuid4().hex[:12]}"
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
                    Rol(id=2, nombre="medio oficial"),
                    Rol(id=3, nombre="peon"),
                    Tarea(id=7, nombre="soldadura", rubro="taller"),
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                ]
            )
            db.flush()
            db.add(Tarea(id=8, nombre="traslado", rubro="traslado"))
            db.flush()
            db.add(ReglaTiempo(id=1, tarea_id=7, se_cuenta_por="uniones", min_oficial=1))
            db.add(ReglaTiempo(id=2, tarea_id=8, se_cuenta_por="km", min_oficial=1))
            db.add(Calculo(id=1, usuario_id=1, nombre="Obra", fecha=date(2026, 12, 1)))
            db.add(Calculo(id=2, usuario_id=1, nombre="Vacía", fecha=date(2026, 12, 1)))
            db.flush()
            db.add_all(
                Item(id=i, calculo_id=1, nro_item=i, tipo_trabajo_id=1, nombre="P", uniones=8)
                for i in (1, 2, 3)
            )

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


def test_obra_de_tres_items_guarda_el_traslado_una_vez(db_y_cliente, monkeypatch):
    sesiones, client = db_y_cliente
    pedidos = []
    monkeypatch.setattr(
        api, "pedir_al_core", lambda p, token: pedidos.append((p, token)) or RESPUESTA
    )
    monkeypatch.setattr(api.settings, "modulo_ia_url", "")  # sin IA: no depende del .env

    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)

    assert r.status_code == 201
    assert len(pedidos) == 1  # una llamada para toda la obra
    assert pedidos[0][1] == "token-del-usuario"
    assert [i["id"] for i in pedidos[0][0]["items"]] == [1, 2, 3]
    assert "margen_error_pct" not in pedidos[0][0]
    cuerpo = r.json()
    # Los avisos del Core van primero; después, los del k-NN (sin IA configurada, uno por ítem).
    assert cuerpo["aviso"] == (
        "Ítem 3: pintura: falta superficie\n"
        "Ítem 3: horas por reglas incompletas (faltan datos)\n"
        "Ítem 1: No se usó k-NN: el módulo de IA no respondió\n"
        "Ítem 2: No se usó k-NN: el módulo de IA no respondió\n"
        "Ítem 3: No se usó k-NN: el módulo de IA no respondió"
    )
    # 3 x (10 + 4) de soldadura + 6 de traslado, con 10 % de margen
    assert cuerpo["total_horas"] == "52.80"
    assert (cuerpo["horas_min"], cuerpo["horas_max"]) == ("42.00", "69.00")
    assert cuerpo["confianza"] == "por_parametros"
    assert all(d["explicacion"] for d in cuerpo["detalles"])
    with sesiones() as db:
        filas = db.scalars(select(DetalleEstimacion).order_by(DetalleEstimacion.id)).all()
        traslado = [f for f in filas if f.tarea_id == 8]
        assert [(f.item_id, f.regla_id, f.horas_reglas) for f in traslado] == [
            (i, 2, Decimal("2.00")) for i in (1, 2, 3)
        ]
        assert sum(f.horas_reglas for f in traslado) == Decimal("6.00")
        assert traslado[0].explicacion["parte_del_calculo"] == pytest.approx(1 / 3)
        sold = [f for f in filas if f.tarea_id == 7 and f.item_id == 1]
        assert [(f.rol_id, f.horas_sugeridas) for f in sold] == [
            (1, Decimal("11.00")),
            (3, Decimal("4.40")),
        ]
        assert sold[0].explicacion["tiempo_preparacion_min"] == 30.0
        assert (sold[0].horas_min, sold[0].horas_max) == (Decimal("8.57"), Decimal("15.00"))
        est = db.scalars(select(Estimacion)).one()
        assert est.total_horas == Decimal("52.80")

    ficha = client.get("/api/v1/calculos/1", headers=TOKEN).json()["ultima_estimacion"]
    assert ficha["total_horas"] == "52.80"
    assert sum(1 for d in ficha["detalles"] if d["tarea_nombre"] == "traslado") == 3
    assert ficha["detalles"][0]["explicacion"]["cantidad"] == 8.0


def test_core_caido_no_guarda_nada(db_y_cliente, monkeypatch):
    sesiones, client = db_y_cliente

    def caido(payload, token):
        raise httpx.ConnectError("no responde")

    monkeypatch.setattr(api, "pedir_al_core", caido)
    assert client.post("/api/v1/calculos/1/estimar", headers=TOKEN).status_code == 502
    with sesiones() as db:
        assert db.scalars(select(Estimacion)).all() == []


@pytest.mark.parametrize(
    ("campo", "valor", "mensaje_log"),
    [
        ("horas_min", None, "falta horas_min"),
        ("items", None, "falta items"),
        ("horas_min", "abc", "InvalidOperation"),
    ],
)
def test_respuesta_invalida_del_core_no_guarda_nada(
    db_y_cliente, monkeypatch, caplog, campo, valor, mensaje_log
):
    sesiones, client = db_y_cliente
    respuesta = deepcopy(RESPUESTA)
    objeto = respuesta if campo == "items" else respuesta["items"][0]["detalle"][0]
    if valor is None:
        del objeto[campo]
    else:
        objeto[campo] = valor
    monkeypatch.setattr(api, "pedir_al_core", lambda payload, token: respuesta)

    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)

    assert r.status_code == 502
    assert r.json() == {"detail": "El módulo determinista devolvió una respuesta inválida"}
    assert mensaje_log in caplog.text
    assert "falta superficie" not in caplog.text
    with sesiones() as db:
        assert db.scalars(select(Estimacion)).all() == []
        assert db.scalars(select(DetalleEstimacion)).all() == []


def test_calculo_sin_items_es_409(db_y_cliente):
    _, client = db_y_cliente
    assert client.post("/api/v1/calculos/2/estimar", headers=TOKEN).status_code == 409
