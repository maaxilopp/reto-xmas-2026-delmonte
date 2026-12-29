from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.models import (
    AjusteHoras,
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/calculos/1/horas"


@pytest.fixture
def api_con_db(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for modelo in (Usuario, Calculo, Estimacion, DetalleEstimacion, AjusteHoras):
        modelo.__table__.create(engine)
    sesion = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    with sesion.begin() as db:
        db.add(Usuario(id=1, nombre="Usuario Demo", cedula="12345672", password_hash="x"))

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    try:
        with TestClient(app) as cliente:
            yield cliente, sesion
    finally:
        engine.dispose()


def _detalle(id: int, horas: str) -> DetalleEstimacion:
    return DetalleEstimacion(
        id=id,
        item_id=1,
        tarea_id=id,
        rol_id=1,
        horas_reglas=Decimal(horas),
        horas_sugeridas=Decimal(horas),
    )


def _cargar(sesion, estado="en_cotizacion", con_estimacion=True):
    with sesion.begin() as db:
        db.add(Calculo(id=1, usuario_id=1, nombre="Portón", fecha=date(2026, 12, 9), estado=estado))
        if con_estimacion:
            db.add(
                Estimacion(
                    id=1,
                    calculo_id=1,
                    margen_error_pct=Decimal("10"),
                    version_reglas="v1",
                    total_horas=Decimal("30"),
                    detalles=[_detalle(1, "12"), _detalle(2, "18")],
                )
            )


def test_ajustar_detalle_conserva_sugeridas_y_registra_historial(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion)

    r = cliente.put(URL, json={"motivo": "Soldador nuevo", "detalles": [{"id": 1, "horas": "15"}]})

    assert r.status_code == 200, r.text
    datos = r.json()
    assert Decimal(datos["total_horas"]) == 33
    d1 = next(d for d in datos["detalles"] if d["id"] == 1)
    assert (Decimal(d1["horas_sugeridas"]), Decimal(d1["horas_ajustadas"])) == (12, 15)
    assert d1["motivo_ajuste"] == "Soldador nuevo"
    with sesion() as db:
        detalle = db.get(DetalleEstimacion, 1)
        assert detalle.horas_reglas == Decimal("12") and detalle.horas_sugeridas == Decimal("12")
        ajuste = db.scalars(select(AjusteHoras)).one()
        assert (ajuste.detalle_id, ajuste.horas_anteriores, ajuste.horas_nuevas) == (
            1,
            Decimal("12"),
            Decimal("15"),
        )
        assert ajuste.motivo == "Soldador nuevo"


def test_segundo_ajuste_registra_el_valor_ajustado_anterior(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion)
    cliente.put(URL, json={"motivo": "uno", "detalles": [{"id": 1, "horas": "15"}]})

    r = cliente.put(URL, json={"motivo": "dos", "detalles": [{"id": 1, "horas": "10"}]})

    assert r.status_code == 200
    with sesion() as db:
        ajustes = db.scalars(select(AjusteHoras).order_by(AjusteHoras.id)).all()
        assert [(a.horas_anteriores, a.horas_nuevas, a.motivo) for a in ajustes] == [
            (Decimal("12"), Decimal("15"), "uno"),
            (Decimal("15"), Decimal("10"), "dos"),
        ]
        assert db.get(DetalleEstimacion, 1).horas_sugeridas == Decimal("12")


def test_ajustar_total_del_calculo_no_pisa_total_horas(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion)

    r = cliente.put(URL, json={"motivo": "Obra con lluvia", "total_horas": "40"})

    assert r.status_code == 200
    datos = r.json()
    assert (Decimal(datos["total_horas"]), Decimal(datos["horas_ajustadas"])) == (30, 40)
    assert datos["motivo_ajuste"] == "Obra con lluvia"
    with sesion() as db:
        ajuste = db.scalars(select(AjusteHoras)).one()
        assert ajuste.detalle_id is None
        assert (ajuste.horas_anteriores, ajuste.horas_nuevas) == (Decimal("30"), Decimal("40"))


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"detalles": [{"id": 1, "horas": "15"}]},
        {"motivo": "", "detalles": [{"id": 1, "horas": "15"}]},
        {"motivo": "   ", "total_horas": "40"},
        {"motivo": "sin nada que ajustar"},
        {"motivo": "negativo", "total_horas": "-1"},
        {"motivo": "repetido", "detalles": [{"id": 1, "horas": "1"}, {"id": 1, "horas": "2"}]},
    ],
)
def test_cuerpo_invalido_devuelve_422_sin_cambios(api_con_db, cuerpo):
    cliente, sesion = api_con_db
    _cargar(sesion)

    assert cliente.put(URL, json=cuerpo).status_code == 422
    with sesion() as db:
        assert db.scalars(select(AjusteHoras)).all() == []
        assert db.get(DetalleEstimacion, 1).horas_ajustadas is None


def test_detalle_de_otra_estimacion_devuelve_422(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion)

    r = cliente.put(URL, json={"motivo": "x", "detalles": [{"id": 99, "horas": "1"}]})

    assert r.status_code == 422
    with sesion() as db:
        assert db.scalars(select(AjusteHoras)).all() == []


def test_calculo_inexistente_devuelve_404(api_con_db):
    cliente, _ = api_con_db
    assert cliente.put(URL, json={"motivo": "x", "total_horas": "1"}).status_code == 404


def test_calculo_sin_estimacion_devuelve_409(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion, con_estimacion=False)
    assert cliente.put(URL, json={"motivo": "x", "total_horas": "1"}).status_code == 409


@pytest.mark.parametrize("estado", ["terminado", "rechazado"])
def test_calculo_cerrado_devuelve_409(api_con_db, estado):
    cliente, sesion = api_con_db
    _cargar(sesion, estado=estado)
    assert cliente.put(URL, json={"motivo": "x", "total_horas": "1"}).status_code == 409


def test_ajustar_detalle_y_total_a_la_vez_registra_el_total_previo(api_con_db):
    cliente, sesion = api_con_db
    _cargar(sesion)

    r = cliente.put(
        URL, json={"motivo": "ambos", "total_horas": "40", "detalles": [{"id": 1, "horas": "15"}]}
    )

    assert r.status_code == 200
    assert Decimal(r.json()["total_horas"]) == 33
    with sesion() as db:
        total = db.scalars(select(AjusteHoras).where(AjusteHoras.detalle_id.is_(None))).one()
        assert (total.horas_anteriores, total.horas_nuevas) == (Decimal("30"), Decimal("40"))
