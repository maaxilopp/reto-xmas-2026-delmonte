"""Dar de baja un material usado en un ítem, contra Postgres (esquema temporal)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Calculo, Item, Lleva, Material, TipoTrabajo, Usuario
from app.infrastructure.db.session import get_db
from app.main import app


@pytest.fixture
def db_y_cliente():
    esquema = f"test_materiales_{uuid.uuid4().hex[:12]}"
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
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                    Material(id=1, nombre="Caño 40x40", familia="perfil", unidad="barra"),
                ]
            )
            db.flush()
            db.add(
                Calculo(
                    id=1, usuario_id=1, nombre="Obra", fecha=date(2026, 12, 1), estado="en_curso"
                )
            )
            db.flush()
            db.add(Item(id=1, calculo_id=1, nro_item=1, tipo_trabajo_id=1, nombre="Portón"))
            db.flush()
            db.add(Lleva(item_id=1, material_id=1, cantidad=Decimal("3")))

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


def test_dar_de_baja_un_material_usado_no_toca_el_item(db_y_cliente):
    sesiones, client = db_y_cliente

    r = client.delete("/api/v1/materiales/1")

    assert r.status_code == 200
    assert client.get("/api/v1/materiales").json()["total"] == 0
    with sesiones() as db:
        assert db.get(Material, 1).activo is False
        lleva = db.get(Lleva, (1, 1))
        assert lleva is not None and lleva.cantidad == Decimal("3")
