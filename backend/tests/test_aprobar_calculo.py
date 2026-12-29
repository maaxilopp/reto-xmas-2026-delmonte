"""Aprobar un cálculo (#14): casos de uso con objetos falsos y la API contra Postgres."""

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app.application.aprobar_calculo import aprobar_calculo
from app.application.errores import Conflicto, NoEncontrado
from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Calculo, Estimacion, Usuario
from app.infrastructure.db.session import get_db
from app.main import app


class AprobacionesFalsas:
    def __init__(self, calculo, originales):
        self.calculo, self._originales, self.flushes = calculo, originales, 0

    def obtener_calculo(self, calculo_id):
        return self.calculo

    def originales(self, calculo_id):
        return self._originales

    def flush(self):
        self.flushes += 1


def _est(id, definitiva=False):
    return SimpleNamespace(id=id, es_definitiva=definitiva)


def test_la_ultima_original_queda_definitiva_y_las_otras_no():
    calculo = SimpleNamespace(id=1, estado="en_cotizacion")
    originales = [_est(1, True), _est(2), _est(3)]
    repo = AprobacionesFalsas(calculo, originales)

    r = aprobar_calculo(1, repo)

    assert (r.estado, r.estimacion_id) == ("aprobado", 3)
    assert calculo.estado == "aprobado"
    assert [e.es_definitiva for e in originales] == [False, False, True]
    assert repo.flushes == 1


def test_calculo_inexistente():
    with pytest.raises(NoEncontrado):
        aprobar_calculo(1, AprobacionesFalsas(None, []))


@pytest.mark.parametrize("estado", ["en_curso", "terminado", "rechazado"])
def test_estados_que_no_se_aprueban(estado):
    calculo = SimpleNamespace(id=1, estado=estado)
    with pytest.raises(Conflicto, match=estado):
        aprobar_calculo(1, AprobacionesFalsas(calculo, [_est(1)]))
    assert calculo.estado == estado


def test_sin_estimacion_original():
    calculo = SimpleNamespace(id=1, estado="en_cotizacion")
    with pytest.raises(Conflicto, match="estimación original"):
        aprobar_calculo(1, AprobacionesFalsas(calculo, []))
    assert calculo.estado == "en_cotizacion"


@pytest.fixture
def db_y_cliente():
    esquema = f"test_aprobar_{uuid.uuid4().hex[:12]}"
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
            db.add(Usuario(id=1, nombre="Ana", cedula="12345672", password_hash="x"))
            db.flush()
            for id, estado in ((1, "en_cotizacion"), (2, "en_cotizacion"), (3, "terminado")):
                db.add(
                    Calculo(
                        id=id, usuario_id=1, nombre="Obra", fecha=date(2026, 12, 1), estado=estado
                    )
                )
            db.flush()
            # Cálculo 1: dos originales (la 1 ya definitiva) y una retroactiva. Cálculo 3: una.
            for id, calculo_id, tipo, definitiva in (
                (1, 1, "original", True),
                (2, 1, "original", False),
                (3, 1, "retroactiva", False),
                (4, 3, "original", False),
            ):
                db.add(
                    Estimacion(
                        id=id,
                        calculo_id=calculo_id,
                        tipo=tipo,
                        es_definitiva=definitiva,
                        margen_error_pct=10,
                        version_reglas="v1",
                        total_horas=10,
                    )  # fmt: skip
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


def test_aprueba_y_deja_una_sola_definitiva(db_y_cliente):
    sesiones, client = db_y_cliente

    r = client.post("/api/v1/calculos/1/aprobar")

    assert r.status_code == 200
    assert r.json() == {"calculo_id": 1, "estado": "aprobado", "estimacion_id": 2}
    with sesiones() as db:
        definitivas = db.scalars(select(Estimacion.id).where(Estimacion.es_definitiva)).all()
        assert definitivas == [2]
        assert db.get(Calculo, 1).estado == "aprobado"
    # Aprobar de nuevo no rompe el índice único.
    assert client.post("/api/v1/calculos/1/aprobar").status_code == 200


def test_errores(db_y_cliente):
    _, client = db_y_cliente
    assert client.post("/api/v1/calculos/99/aprobar").status_code == 404
    assert client.post("/api/v1/calculos/2/aprobar").status_code == 409  # sin estimación
    assert client.post("/api/v1/calculos/3/aprobar").status_code == 409  # terminado
    assert client.post("/api/v1/calculos/0/aprobar").status_code == 422
