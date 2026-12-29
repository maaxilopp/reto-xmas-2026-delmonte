"""Flujo principal (issue #26) sobre PostgreSQL, con login real y el Core mockeado.

Cada criterio del issue es un test; las fixtures arman los pasos previos del flujo.
El Core se reemplaza en `pedir_al_core` (el cliente propio del backend) y la IA queda apagada.
"""

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1 import estimar as api_estimar
from app.core.config import settings
from app.core.seguridad import hashear_password
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    AjusteHoras,
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Lleva,
    Material,
    RegistroHoras,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app

pytestmark = pytest.mark.sin_sesion  # login real por /auth/login, sin override de usuario

API = "/api/v1"
CEDULA = "12345672"
PASSWORD = "clave-de-prueba"
MOTIVO = "Ajuste por experiencia del taller"
INEXISTENTE = 2147483647


def _ok(respuesta, codigo):
    assert respuesta.status_code == codigo, respuesta.text
    return respuesta.json()


@pytest.fixture
def entorno(monkeypatch):
    """Esquema aislado en PostgreSQL con el catálogo mínimo y un usuario con contraseña."""
    if not settings.database_url.startswith(("postgresql://", "postgresql+")):
        pytest.skip("Este flujo de integración requiere PostgreSQL (DATABASE_URL)")

    schema = f"test_flujo_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(connection, _):
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{schema}"')

    try:
        Base.metadata.create_all(engine)
        sesiones = sessionmaker(engine, autoflush=False, expire_on_commit=False)
        with sesiones.begin() as db:
            tarea = Tarea(nombre="soldadura", rubro="taller")
            rol = Rol(nombre="oficial")
            tipo = TipoTrabajo(codigo="porton", nombre="Portón")
            material = Material(
                nombre="Caño hueco",
                familia="perfil",
                unidad="barra",
                largo_barra_m=Decimal("6"),
                peso_kg_m=Decimal("2"),
                hueco=True,
            )
            db.add_all([tarea, rol, tipo, material])
            db.add(
                Usuario(nombre="Ana", cedula=CEDULA, password_hash=hashear_password(PASSWORD)),
            )
            db.flush()
            regla = ReglaTiempo(tarea_id=tarea.id, se_cuenta_por="uniones", min_oficial=1)
            db.add(regla)
            db.flush()
            ids = SimpleNamespace(
                tarea=tarea.id, rol=rol.id, tipo=tipo.id, material=material.id, regla=regla.id
            )

        def _get_db():
            with sesiones() as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, _get_db)
        monkeypatch.setattr(api_estimar.settings, "modulo_ia_url", "")  # IA apagada
        with TestClient(app) as client:
            token = _ok(
                client.post(f"{API}/auth/login", json={"cedula": CEDULA, "password": PASSWORD}),
                200,
            )["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            yield SimpleNamespace(client=client, sesiones=sesiones, ids=ids, token=token)
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def core(entorno, monkeypatch):
    """Core mockeado en el cliente del backend. Respuesta enlatada: 4 h de soldadura por ítem."""
    pedidos = []

    def falso_core(payload, token):
        pedidos.append((payload, token))
        detalle = {
            "regla_id": entorno.ids.regla,
            "tarea": "soldadura",
            "horas": 4,
            "horas_por_rol": {"oficial": 4},
            "horas_min": 3,
            "horas_max": 5,
        }
        return {
            "items": [{"id": i["id"], "detalle": [detalle]} for i in payload["items"]],
            "calculo": {"detalle": []},
        }

    monkeypatch.setattr(api_estimar, "pedir_al_core", falso_core)
    return pedidos


@pytest.fixture
def calculo(entorno):
    return _ok(
        entorno.client.post(
            f"{API}/calculos",
            json={
                "nombre": "Portón de prueba",
                "referencia": "INT-001",
                "origen": "manual",
                "fecha": "2026-12-15",
                "distancia_km": "12.50",
            },
        ),
        201,
    )


@pytest.fixture
def calculo_con_item(entorno, calculo):
    ruta = f"{API}/calculos/{calculo['id']}/items"
    item = _ok(
        entorno.client.post(
            ruta,
            json={
                "tipo_trabajo_id": entorno.ids.tipo,
                "nombre": "Hoja principal",
                "cantidad": 1,
                "uniones": 8,
                "lleva_colocacion": True,
            },
        ),
        201,
    )
    con_material = _ok(
        entorno.client.post(
            f"{ruta}/{item['id']}/materiales",
            json={"material_id": entorno.ids.material, "cantidad": "2"},
        ),
        201,
    )
    return SimpleNamespace(
        calculo_id=calculo["id"], item_id=item["id"], metros_perfil=con_material["metros_perfil"]
    )


@pytest.fixture
def estimacion(entorno, calculo_con_item, core):
    return _ok(entorno.client.post(f"{API}/calculos/{calculo_con_item.calculo_id}/estimar"), 201)


@pytest.fixture
def detalle_id(entorno, estimacion):
    with entorno.sesiones() as db:
        return db.scalars(select(DetalleEstimacion.id)).one()


@pytest.fixture
def ajustada(entorno, calculo_con_item, estimacion, detalle_id):
    cuerpo = {"motivo": MOTIVO, "total_horas": "5", "detalles": [{"id": detalle_id, "horas": "5"}]}
    return _ok(
        entorno.client.put(f"{API}/calculos/{calculo_con_item.calculo_id}/horas", json=cuerpo), 200
    )


@pytest.fixture
def aprobado(entorno, calculo_con_item, ajustada):
    return _ok(entorno.client.post(f"{API}/calculos/{calculo_con_item.calculo_id}/aprobar"), 200)


@pytest.fixture
def con_horas_reales(entorno, calculo_con_item, aprobado):
    cuerpo = {
        "tarea_id": entorno.ids.tarea,
        "rol_id": entorno.ids.rol,
        "horas": "6",
        "fecha": "2026-12-15",
    }
    return _ok(
        entorno.client.post(f"{API}/items/{calculo_con_item.item_id}/horas-reales", json=cuerpo),
        201,
    )


def test_login_rechaza_clave_incorrecta(entorno):
    r = entorno.client.post(f"{API}/auth/login", json={"cedula": CEDULA, "password": "otra"})
    assert r.status_code == 401


def test_creacion_del_calculo(entorno, calculo):
    assert calculo["estado"] == "en_cotizacion"
    with entorno.sesiones() as db:
        assert db.get(Calculo, calculo["id"]).nombre == "Portón de prueba"


def test_item_y_asociacion_de_material(entorno, calculo_con_item):
    with entorno.sesiones() as db:
        item = db.get(Item, calculo_con_item.item_id)
        assert item.calculo_id == calculo_con_item.calculo_id
        assert item.materiales[0].material_id == entorno.ids.material
        lleva = db.get(Lleva, (calculo_con_item.item_id, entorno.ids.material))
        assert lleva.cantidad == 2
    assert Decimal(str(calculo_con_item.metros_perfil)) == 12  # 2 barras x 6 m


def test_estimacion_con_el_core_y_su_persistencia(entorno, calculo_con_item, estimacion, core):
    assert estimacion["tipo"] == "original"
    assert estimacion["total_horas"] == "4.40"  # 4 h x margen predeterminado de 10 %
    payload, token = core[0]
    assert (len(core), token) == (1, entorno.token)
    assert payload["items"][0]["uniones"] == 8
    assert payload["items"][0]["tipo_trabajo"] == "porton"
    assert payload["distancia_km"] == 12.5
    with entorno.sesiones() as db:
        guardada = db.get(Estimacion, estimacion["id"])
        assert guardada.total_horas == Decimal("4.40")
        detalle = db.scalars(select(DetalleEstimacion)).one()
        assert detalle.item_id == calculo_con_item.item_id
        assert (detalle.tarea_id, detalle.rol_id) == (entorno.ids.tarea, entorno.ids.rol)
        assert detalle.regla_id == entorno.ids.regla
        assert (detalle.horas_reglas, detalle.horas_sugeridas) == (Decimal("4.00"), Decimal("4.40"))


def test_ajuste_de_horas_guarda_detalle_e_historial(entorno, estimacion, detalle_id, ajustada):
    assert ajustada["motivo_ajuste"] == MOTIVO
    with entorno.sesiones() as db:
        detalle = db.get(DetalleEstimacion, detalle_id)
        assert (detalle.horas_sugeridas, detalle.horas_ajustadas) == (Decimal("4.40"), Decimal("5"))
        ajuste = db.scalars(select(AjusteHoras).where(AjusteHoras.detalle_id == detalle_id)).one()
        assert ajuste.motivo == MOTIVO
        assert (ajuste.horas_anteriores, ajuste.horas_nuevas) == (Decimal("4.40"), Decimal("5"))
        assert db.get(Estimacion, estimacion["id"]).horas_ajustadas == Decimal("5")


def test_ajuste_sin_motivo_da_422(entorno, calculo_con_item, estimacion, detalle_id):
    cuerpo = {"total_horas": "5", "detalles": [{"id": detalle_id, "horas": "5"}]}
    r = entorno.client.put(f"{API}/calculos/{calculo_con_item.calculo_id}/horas", json=cuerpo)
    assert r.status_code == 422
    with entorno.sesiones() as db:
        assert db.scalars(select(AjusteHoras)).first() is None


def test_aprobar_deja_la_estimacion_definitiva(entorno, calculo_con_item, estimacion, aprobado):
    assert (aprobado["estado"], aprobado["estimacion_id"]) == ("aprobado", estimacion["id"])
    with entorno.sesiones() as db:
        assert db.get(Calculo, calculo_con_item.calculo_id).estado == "aprobado"
        assert db.get(Estimacion, estimacion["id"]).es_definitiva


def test_registro_y_consulta_de_horas_reales(entorno, calculo_con_item, con_horas_reales):
    listado = _ok(
        entorno.client.get(f"{API}/calculos/{calculo_con_item.calculo_id}/horas-reales"), 200
    )
    assert (listado["total"], listado["items"]) == (1, [con_horas_reales])
    assert listado["items"][0]["horas"] == "6.00"
    with entorno.sesiones() as db:
        assert db.scalars(select(RegistroHoras)).one().horas == Decimal("6.00")


def test_cierre_calcula_los_desvios(entorno, calculo_con_item, estimacion, con_horas_reales):
    cierre = _ok(entorno.client.post(f"{API}/calculos/{calculo_con_item.calculo_id}/realizar"), 200)
    assert cierre["estado"] == "terminado"
    assert cierre["estimacion_id"] == estimacion["id"]
    (item,) = cierre["items"]
    (por_rol,) = item["por_rol"]
    assert por_rol["rol"] == "oficial"
    for nivel in (cierre["total"], item, por_rol):
        assert Decimal(nivel["horas_estimadas"]) == 5
        assert Decimal(nivel["horas_reales"]) == 6
        assert Decimal(nivel["desvio_horas"]) == 1
        assert Decimal(nivel["desvio_pct"]) == 20
    with entorno.sesiones() as db:
        assert db.get(Calculo, calculo_con_item.calculo_id).estado == "terminado"
    # ya terminado: no se vuelve a cerrar
    assert (
        entorno.client.post(f"{API}/calculos/{calculo_con_item.calculo_id}/realizar").status_code
        == 409
    )


def test_estimar_calculo_inexistente_da_404(entorno, core):
    assert entorno.client.post(f"{API}/calculos/{INEXISTENTE}/estimar").status_code == 404
    assert core == []  # no se llamó al Core


def test_estimar_sin_items_da_409(entorno, calculo, core):
    assert entorno.client.post(f"{API}/calculos/{calculo['id']}/estimar").status_code == 409
    with entorno.sesiones() as db:
        assert db.scalars(select(Estimacion)).first() is None


def test_realizar_sin_horas_reales_da_409(entorno, calculo_con_item, aprobado):
    r = entorno.client.post(f"{API}/calculos/{calculo_con_item.calculo_id}/realizar")
    assert r.status_code == 409
    assert r.json()["detail"] == "El cálculo no tiene horas reales registradas"


def test_item_con_cantidad_cero_da_422(entorno, calculo):
    r = entorno.client.post(
        f"{API}/calculos/{calculo['id']}/items",
        json={"tipo_trabajo_id": entorno.ids.tipo, "nombre": "Item inválido", "cantidad": 0},
    )
    assert r.status_code == 422
    with entorno.sesiones() as db:
        assert db.scalar(select(Item.id).where(Item.nombre == "Item inválido")) is None
