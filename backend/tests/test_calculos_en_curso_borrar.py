"""Pasar a en curso y borrar cálculos en cotización: unitarios y API contra Postgres."""

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1.archivos import get_almacenamiento
from app.application.errores import Conflicto, NoEncontrado
from app.application.iniciar_calculo import iniciar_calculo
from app.application.rechazar_calculo import rechazar_calculo
from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    AjusteHoras,
    Archivo,
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Lleva,
    Material,
    Procesamiento,
    Referencia,
    RegistroHoras,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app


class Calculos:
    def __init__(self, calculo):
        self.calculo = calculo

    def obtener_calculo(self, calculo_id):
        return self.calculo


def test_inicia_un_aprobado():
    calculo = SimpleNamespace(id=1, estado="aprobado")
    assert iniciar_calculo(1, Calculos(calculo)) == "en_curso"
    assert calculo.estado == "en_curso"


def test_inicio_de_inexistente():
    with pytest.raises(NoEncontrado):
        iniciar_calculo(1, Calculos(None))


@pytest.mark.parametrize("estado", ["en_cotizacion", "en_curso", "terminado", "rechazado"])
def test_inicio_desde_otro_estado(estado):
    with pytest.raises(Conflicto, match=estado):
        iniciar_calculo(1, Calculos(SimpleNamespace(id=1, estado=estado)))


@pytest.mark.parametrize("estado", ["en_cotizacion", "aprobado"])
def test_rechaza_cotizacion_y_aprobado(estado):
    calculo = SimpleNamespace(id=1, estado=estado)
    assert rechazar_calculo(1, Calculos(calculo)) == "rechazado"


def test_rechazo_de_inexistente():
    with pytest.raises(NoEncontrado):
        rechazar_calculo(1, Calculos(None))


@pytest.mark.parametrize("estado", ["en_curso", "terminado", "rechazado"])
def test_rechazo_desde_otro_estado(estado):
    with pytest.raises(Conflicto, match=estado):
        rechazar_calculo(1, Calculos(SimpleNamespace(id=1, estado=estado)))


class AlmacenamientoFalso:
    def __init__(self):
        self.eliminados = []

    def eliminar(self, storage_key):
        self.eliminados.append(storage_key)


@pytest.fixture
def db_y_cliente():
    esquema = f"test_borrar_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion, _):
        with conexion.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{esquema}"')

    almacenamiento = AlmacenamientoFalso()
    try:
        Base.metadata.create_all(engine)
        sesiones = sessionmaker(engine, expire_on_commit=False)
        with sesiones.begin() as db:
            db.add_all(
                [
                    Usuario(id=1, nombre="Ana", cedula="12345672", password_hash="x"),
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                    Material(id=1, nombre="Caño", familia="perfil", unidad="barra"),
                    Tarea(id=1, nombre="corte", rubro="taller"),
                    Rol(id=1, nombre="Oficial"),
                ]
            )
            db.flush()
            for id, estado in ((1, "en_cotizacion"), (2, "aprobado"), (3, "en_curso")):
                db.add(
                    Calculo(id=id, usuario_id=1, nombre="O", fecha=date(2026, 12, 1), estado=estado)
                )
            db.add(
                Calculo(id=4, usuario_id=1, nombre="O", fecha=date(2026, 12, 1), estado="terminado")
            )
            db.flush()
            # Cálculo 1 con todo lo que cuelga; cálculo 4 con un ítem para no borrarlo por error.
            for id, calculo_id in ((1, 1), (2, 4)):
                db.add(
                    Item(id=id, calculo_id=calculo_id, nro_item=1, tipo_trabajo_id=1, nombre="P")
                )
            db.flush()
            db.add(Lleva(item_id=1, material_id=1, cantidad=2))
            db.add(RegistroHoras(item_id=1, nro_registro=1, horas=3, fecha=date(2026, 12, 2)))
            db.add(
                Estimacion(
                    id=1, calculo_id=1, margen_error_pct=10, version_reglas="v1", total_horas=10
                )
            )
            db.flush()
            db.add(
                DetalleEstimacion(
                    id=1,
                    estimacion_id=1,
                    item_id=1,
                    tarea_id=1,
                    rol_id=1,
                    horas_reglas=1,
                    horas_sugeridas=1,
                )  # fmt: skip
            )
            db.flush()
            db.add(
                AjusteHoras(
                    estimacion_id=1, detalle_id=1, horas_anteriores=1, horas_nuevas=2, motivo="x"
                )
            )
            db.add(
                Referencia(
                    estimacion_id=1,
                    item_id=1,
                    item_historico_id=2,
                    similitud=1,
                    ratio=1,
                    posicion=1,
                )
            )
            db.add(
                Archivo(
                    id=1,
                    calculo_id=1,
                    tipo="foto",
                    storage_key="k1",
                    nombre_original="a.jpg",
                    mime="image/jpeg",
                    tamano_bytes=1,
                )  # fmt: skip
            )
            db.flush()
            db.add(Procesamiento(calculo_id=1, archivo_id=1, tipo="transcripcion_audio"))

        def _get_db():
            with sesiones() as db:
                yield db

        app.dependency_overrides[get_db] = _get_db
        app.dependency_overrides[get_almacenamiento] = lambda: almacenamiento
        yield sesiones, TestClient(app), almacenamiento
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_almacenamiento, None)
        engine.dispose()
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA "{esquema}" CASCADE'))
        admin.dispose()


def test_iniciar_pasa_a_en_curso(db_y_cliente):
    sesiones, client, _ = db_y_cliente
    r = client.post("/api/v1/calculos/2/iniciar")
    assert r.status_code == 200
    assert r.json() == {"calculo_id": 2, "estado": "en_curso"}
    with sesiones() as db:
        assert db.get(Calculo, 2).estado == "en_curso"


def test_iniciar_errores(db_y_cliente):
    _, client, _ = db_y_cliente
    assert client.post("/api/v1/calculos/99/iniciar").status_code == 404
    assert client.post("/api/v1/calculos/0/iniciar").status_code == 422
    for id in (1, 3, 4):  # en cotización, ya en curso, terminado
        r = client.post(f"/api/v1/calculos/{id}/iniciar")
        assert r.status_code == 409
        assert "estado" in r.json()["detail"]


def test_realizar_acepta_en_curso(db_y_cliente):
    # El cierre solo rechaza terminado y rechazado: un en curso llega a pedir horas reales.
    _, client, _ = db_y_cliente
    client.post("/api/v1/calculos/2/iniciar")
    r = client.post("/api/v1/calculos/2/realizar", headers={"Authorization": "Bearer x"})
    assert r.status_code == 409
    assert "horas reales" in r.json()["detail"]


def test_rechazar_api(db_y_cliente):
    sesiones, client, _ = db_y_cliente
    for id in (1, 2):
        r = client.post(f"/api/v1/calculos/{id}/rechazar")
        assert r.status_code == 200
        assert r.json() == {"calculo_id": id, "estado": "rechazado"}
    assert client.post("/api/v1/calculos/99/rechazar").status_code == 404
    assert client.post("/api/v1/calculos/0/rechazar").status_code == 422
    for id in (3, 4, 1):  # en curso, terminado, ya rechazado
        assert client.post(f"/api/v1/calculos/{id}/rechazar").status_code == 409
    with sesiones() as db:
        assert db.get(Calculo, 1).estado == "rechazado"


def test_borrar_quita_todo_y_los_objetos(db_y_cliente):
    sesiones, client, almacenamiento = db_y_cliente
    r = client.delete("/api/v1/calculos/1")
    assert r.status_code == 204
    assert almacenamiento.eliminados == ["k1"]
    with sesiones() as db:
        for modelo in (Item, Lleva, RegistroHoras, Estimacion, DetalleEstimacion, AjusteHoras):
            assert db.scalar(select(func.count()).select_from(modelo).where(
                *([modelo.item_id == 1] if modelo in (Lleva, RegistroHoras) else [])
                + ([modelo.id == 1] if modelo in (Item, Estimacion, DetalleEstimacion) else [])
            )) == 0  # fmt: skip
        assert db.get(Calculo, 1) is None
        assert db.scalar(select(func.count()).select_from(Archivo)) == 0
        assert db.scalar(select(func.count()).select_from(Procesamiento)) == 0
        assert db.scalar(select(func.count()).select_from(Referencia)) == 0
        assert db.get(Calculo, 4) is not None and db.get(Item, 2) is not None
    assert client.get("/api/v1/calculos/1").status_code == 404


def test_borrar_errores(db_y_cliente):
    sesiones, client, almacenamiento = db_y_cliente
    assert client.delete("/api/v1/calculos/99").status_code == 404
    assert client.delete("/api/v1/calculos/0").status_code == 422
    for id in (2, 3, 4):  # aprobado, en curso, terminado
        r = client.delete(f"/api/v1/calculos/{id}")
        assert r.status_code == 409
        assert "estado" in r.json()["detail"]
    assert almacenamiento.eliminados == []
    with sesiones() as db:
        assert db.scalar(select(func.count()).select_from(Calculo)) == 4


@pytest.mark.sin_sesion
@pytest.mark.parametrize(
    "metodo, ruta",
    [("post", "/calculos/1/iniciar"), ("post", "/calculos/1/rechazar"), ("delete", "/calculos/1")],
)
def test_exigen_sesion(metodo, ruta):
    assert getattr(TestClient(app), metodo)(f"/api/v1{ruta}").status_code == 401
