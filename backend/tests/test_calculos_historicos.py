from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1 import calculos_historicos as api
from app.application.importacion_historica import procesar_importacion_historica
from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    Archivo,
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Lleva,
    Material,
    Parametro,
    Procesamiento,
    RegistroHoras,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.repositorios.procesamientos import RepositorioProcesamientosSQL
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/calculos/historicos"
TOKEN = {"Authorization": "Bearer token-de-prueba"}
OBRA = b"id,nombre,fecha,estado\n1,Obra anterior,2026-11-20,realizado\n"
ITEM = b"id,calculo_id,nro_item,tipo_trabajo,nombre,complejidad\n1,1,1,porton,Porton,3\n"
CARACTERISTICAS = b"item_id,caracteristica,valor\n1,cantidad_hojas,2\n"
HORAS = (
    b"item_id,nro_registro,fecha_trabajo,es_medido,horas,jornales,rol,tarea\n"
    b"1,1,2026-11-19,si,,0.5,peon,armado_soldadura\n"
)


@pytest.fixture
def api_historica(monkeypatch):
    esquema = f"test_historicos_{uuid4().hex}"
    admin = create_engine(settings.database_url)
    engine = create_engine(
        settings.database_url, connect_args={"options": f"-c search_path={esquema}"}
    )
    with admin.begin() as conexion:
        conexion.execute(text(f'CREATE SCHEMA "{esquema}"'))
    try:
        modelos = (
            Usuario, Calculo, TipoTrabajo, Material, Item, Lleva, Rol, Tarea, RegistroHoras,
            Parametro, ReglaTiempo, Estimacion, DetalleEstimacion, Archivo, Procesamiento,
        )  # fmt: skip
        Base.metadata.create_all(engine, tables=[modelo.__table__ for modelo in modelos])
        sesiones = sessionmaker(engine, expire_on_commit=False)
        with sesiones.begin() as db:
            db.add_all(
                [
                    Usuario(id=1, nombre="Cuadrilla", cedula="12345672", password_hash="test"),
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                    Material(id=1, nombre="Perfil", familia="perfil", unidad="barra"),
                    Rol(id=1, nombre="Peón"),
                    Tarea(id=1, nombre="soldadura", rubro="taller"),
                ]
            )
            db.flush()
            db.add(
                ReglaTiempo(
                    id=1,
                    tarea_id=1,
                    se_cuenta_por="unidad",
                    preparacion_min=15,
                    min_oficial=10,
                )
            )

        def obtener_db():
            with sesiones() as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, obtener_db)
        monkeypatch.setattr(settings, "horas_por_jornada", 9)

        def core_caido(*_args):
            raise httpx.ConnectError("Core no disponible")

        monkeypatch.setattr(api, "pedir_al_core", core_caido)

        def procesar_en_linea(procesamiento_id, obras, usuario_id, token, errores):
            with sesiones() as db:
                procesar_importacion_historica(
                    RepositorioProcesamientosSQL(db),
                    sesiones,
                    procesamiento_id=procesamiento_id,
                    obras=obras,
                    errores_previos=errores,
                    usuario_id=usuario_id,
                    core=api.pedir_al_core,
                    token=token,
                )

        monkeypatch.setitem(
            app.dependency_overrides,
            api.get_procesar_importacion_historica,
            lambda: procesar_en_linea,
        )
        with TestClient(app) as cliente:
            yield cliente, sesiones
    finally:
        engine.dispose()
        with admin.begin() as conexion:
            conexion.execute(text(f'DROP SCHEMA "{esquema}" CASCADE'))
        admin.dispose()


def test_carga_historica_json_guarda_item_material_y_horas(api_historica):
    cliente, sesiones = api_historica
    respuesta = cliente.post(
        URL,
        headers=TOKEN,
        json={
            "nombre": "Obra anterior",
            "fecha": "2026-11-20",
            "items": [
                {
                    "tipo_trabajo_id": 1,
                    "nombre": "Portón",
                    "materiales": [{"material_id": 1, "cantidad": 2}],
                    "registros_horas": [
                        {"horas": 14, "fecha": "2026-11-19", "rol_id": 1, "es_medido": False}
                    ],
                }
            ],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["estimacion_retroactiva"] == "pendiente"
    with sesiones() as db:
        assert db.scalar(select(func.count(Estimacion.id))) == 0
        obra = db.get(Calculo, datos["id"])
        assert obra.estado == "terminado" and obra.usuario_id == 1
        item = obra.items[0]
        assert item.materiales[0].cantidad == Decimal("2")
        assert item.registros_horas[0].horas == Decimal("14")
        assert item.registros_horas[0].tarea_id is None
        assert item.registros_horas[0].es_medido is False


def _respuesta(payload):
    tarea = {"regla_id": 1, "horas_por_rol": {"peon": 2}, "horas_min": 2, "horas_max": 2}
    return {
        "items": [{"id": i["id"], "detalle": [tarea]} for i in payload["items"]],
        "calculo": {"detalle": []},
    }


def test_importar_historico_csv_guarda_retroactiva(api_historica, monkeypatch):
    cliente, sesiones = api_historica

    def core(payload, token):
        assert token == "token-de-prueba"
        assert "margen_error_pct" not in payload
        assert payload["items"][0]["caracteristicas"] == {"cantidad_hojas": 2}
        return _respuesta(payload)

    monkeypatch.setattr(api, "pedir_al_core", core)
    respuesta = cliente.post(
        f"{URL}/importar",
        headers=TOKEN,
        files={
            "calculos": ("calculos.csv", OBRA),
            "items": ("items.csv", ITEM),
            "caracteristicas": ("caracteristicas.csv", CARACTERISTICAS),
            "registro_horas": ("registro_horas.csv", HORAS),
        },
    )
    assert respuesta.status_code == 202, respuesta.text
    procesamiento = respuesta.json()
    assert procesamiento["tipo"] == "importacion_historica"
    assert procesamiento["archivo_id"] is None
    assert procesamiento["estado"] in {"pendiente", "procesando", "listo"}

    estado = cliente.get(f"/api/v1/procesamientos/{procesamiento['id']}", headers=TOKEN)
    assert estado.status_code == 200
    data = estado.json()
    assert data["estado"] == "listo"
    assert data["resultado"]["obras_cargadas"] == 1
    assert data["resultado"]["obras_fallidas"] == 0
    cargada = data["resultado"]["cargadas"][0]
    assert cargada["estimacion_retroactiva"] == "generada"
    with sesiones() as db:
        obra = db.get(Calculo, cargada["calculo_id"])
        assert obra.origen == "importado" and obra.estado == "terminado"
        item = obra.items[0]
        assert item.complejidad == "complejo"
        assert item.caracteristicas == {"cantidad_hojas": 2}
        assert item.registros_horas[0].horas == Decimal("4.50")
        assert item.registros_horas[0].tarea_id == 1
        estimacion = db.get(Estimacion, cargada["estimacion_id"])
        assert estimacion.calculo_id == obra.id
        assert estimacion.tipo == "retroactiva" and estimacion.metodo == "reglas"
        assert estimacion.detalles[0].item_id == item.id
        assert estimacion.detalles[0].horas_reglas == Decimal("2")


def test_importacion_con_fecha_faltante_reporta_error_y_no_guarda_nada(api_historica):
    cliente, sesiones = api_historica
    respuesta = cliente.post(
        f"{URL}/importar",
        headers=TOKEN,
        files={
            "calculos": ("calculos.csv", OBRA),
            "items": ("items.csv", ITEM),
            "registro_horas": ("registro_horas.csv", HORAS.replace(b"2026-11-19", b"")),
        },
    )
    assert respuesta.status_code == 202, respuesta.text
    data = cliente.get(f"/api/v1/procesamientos/{respuesta.json()['id']}", headers=TOKEN).json()
    assert data["estado"] == "listo"
    assert data["resultado"]["obras_cargadas"] == 0
    assert "registro_horas.csv fila 2" in data["resultado"]["errores"][0]["error"]
    with sesiones() as db:
        assert db.scalar(select(func.count(Calculo.id))) == 0


def test_importacion_con_csv_invalido_responde_422(api_historica):
    cliente, _ = api_historica
    respuesta = cliente.post(
        f"{URL}/importar",
        headers=TOKEN,
        files={"calculos": ("calculos.csv", b"columna\nx\n"), "items": ("items.csv", ITEM)},
    )
    assert respuesta.status_code == 422


def test_importacion_parcial_carga_obras_validas_y_reporta_error(api_historica, monkeypatch):
    cliente, sesiones = api_historica
    monkeypatch.setattr(api, "pedir_al_core", lambda payload, _token: _respuesta(payload))
    obras = (
        b"id,nombre,fecha,estado\n"
        b"1,Obra valida,2026-11-20,realizado\n"
        b"2,Obra invalida,2026-11-21,realizado\n"
    )
    items = (
        b"id,calculo_id,nro_item,tipo_trabajo,nombre\n"
        b"1,1,1,porton,Porton valido\n"
        b"2,2,1,porton_inexistente,Porton invalido\n"
    )

    respuesta = cliente.post(
        f"{URL}/importar",
        headers=TOKEN,
        files={"calculos": ("calculos.csv", obras), "items": ("items.csv", items)},
    )

    assert respuesta.status_code == 202, respuesta.text
    data = cliente.get(f"/api/v1/procesamientos/{respuesta.json()['id']}", headers=TOKEN).json()
    assert data["estado"] == "listo"
    assert data["resultado"]["obras_cargadas"] == 1
    assert data["resultado"]["obras_fallidas"] == 1
    assert data["resultado"]["cargadas"][0]["nombre"] == "Obra valida"
    error = data["resultado"]["errores"][0]
    assert error["nombre"] == "Obra invalida"
    assert "no existe en el cat" in error["error"].lower()
    with sesiones() as db:
        nombres = [nombre for (nombre,) in db.execute(select(Calculo.nombre)).all()]
        assert nombres == ["Obra valida"]


def test_importacion_rechaza_mime_invalido(api_historica):
    cliente, _ = api_historica
    respuesta = cliente.post(
        f"{URL}/importar",
        headers=TOKEN,
        files={"calculos": ("c.png", OBRA, "image/png"), "items": ("items.csv", ITEM)},
    )
    assert respuesta.status_code == 415


def test_carga_json_invalida_es_422(api_historica):
    cliente, _ = api_historica
    assert cliente.post(URL, headers=TOKEN, json={"nombre": "x"}).status_code == 422


def test_reintentar_estimacion_pendiente(api_historica, monkeypatch):
    cliente, sesiones = api_historica
    cuerpo = {
        "nombre": "Obra",
        "fecha": "2026-11-20",
        "items": [{"tipo_trabajo_id": 1, "nombre": "Portón"}],
    }
    creada = cliente.post(URL, headers=TOKEN, json=cuerpo).json()
    assert creada["estimacion_retroactiva"] == "pendiente"
    monkeypatch.setattr(
        api,
        "pedir_al_core",
        lambda payload, _token: _respuesta(payload),
    )
    url = f"{URL}/{creada['id']}/estimar"
    assert cliente.post(url, headers=TOKEN).json()["estimacion_retroactiva"] == "generada"
    assert cliente.post(url, headers=TOKEN).status_code == 409
    assert cliente.post(f"{URL}/9999/estimar", headers=TOKEN).status_code == 404
