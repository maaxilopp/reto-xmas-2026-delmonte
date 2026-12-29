"""La migración de #10 deja una sola regla de corte activa por condición (Postgres real)."""

import importlib.util
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, select, text

from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Parametro, ReglaTiempo, Tarea

_ruta = next(Path("alembic/versions").glob("20261211_01_*.py"))
_spec = importlib.util.spec_from_file_location("mig_corte_hueco", _ruta)
migracion = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migracion)


@pytest.fixture
def conexion():
    esquema = f"test_mig_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(con, _):
        with con.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{esquema}"')

    try:
        Base.metadata.create_all(engine)
        with engine.begin() as con:
            con.execute(Tarea.__table__.insert().values(id=1, nombre="corte", rubro="taller"))
            con.execute(
                ReglaTiempo.__table__.insert().values(
                    tarea_id=1, se_cuenta_por="n_cortes", preparacion_min=10, min_oficial=3,
                    min_medio_oficial=0, min_peon=2,
                )
            )  # fmt: skip
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA "{esquema}" CASCADE'))
        admin.dispose()


def _correr(engine, funcion):
    with engine.begin() as con, Operations.context(MigrationContext.configure(con)):
        funcion()


def _activas(engine):
    with engine.connect() as con:
        return con.execute(
            select(ReglaTiempo.condicion, ReglaTiempo.min_oficial, ReglaTiempo.min_peon)
            .where(ReglaTiempo.activa)
            .order_by(ReglaTiempo.condicion)
        ).all()


def test_una_sola_regla_de_corte_activa_por_condicion(conexion):
    _correr(conexion, migracion.upgrade)

    activas = _activas(conexion)
    assert [a.condicion for a in activas] == ["proporcion_hueco<0.5", "proporcion_hueco>=0.5"]
    macizo, hueco = activas
    assert (macizo.min_oficial, macizo.min_peon) == (3, 2)
    assert (hueco.min_oficial, hueco.min_peon) == (Decimal("2.1"), Decimal("1.4"))
    with conexion.connect() as con:
        assert (
            con.execute(
                select(Parametro.valor).where(
                    Parametro.clave == "traslado_factor_peso_por_tonelada"
                )
            ).scalar_one()
            == "0.10"
        )


def test_el_downgrade_vuelve_al_estado_anterior(conexion):
    _correr(conexion, migracion.upgrade)
    _correr(conexion, migracion.downgrade)

    assert [a.condicion for a in _activas(conexion)] == [None]
    with conexion.connect() as con:
        assert con.execute(select(Parametro)).first() is None
