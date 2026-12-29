import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import (
    Calculo,
    Estimacion,
    Item,
    RegistroHoras,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/calculos"


def _calculo(id, nombre, referencia, fecha, estado):
    return Calculo(
        id=id, usuario_id=1, nombre=nombre, referencia=referencia, fecha=fecha, estado=estado
    )


def _item(id, calculo_id, nro, tipo):
    return Item(id=id, calculo_id=calculo_id, nro_item=nro, tipo_trabajo_id=tipo, nombre="Ítem")


def _estimacion(id, calculo_id, horas, **datos):
    return Estimacion(
        id=id,
        calculo_id=calculo_id,
        margen_error_pct=10,
        version_reglas="v1",
        total_horas=horas,
        **datos,
    )


def _horas(item_id, nro, horas):
    return RegistroHoras(
        item_id=item_id, nro_registro=nro, horas=Decimal(horas), fecha=date(2026, 2, 6)
    )


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """Postgres en un esquema temporal: no toca las tablas reales."""
    esquema = f"test_listado_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion_dbapi, _registro):
        with conexion_dbapi.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{esquema}"')

    try:
        Base.metadata.create_all(engine)
        sesion = sessionmaker(engine, expire_on_commit=False)
        with sesion.begin() as db:
            db.add(Usuario(id=1, nombre="Prueba", cedula="12345672", password_hash="x"))
            db.add_all(
                [
                    TipoTrabajo(id=1, codigo="porton", nombre="Portón"),
                    TipoTrabajo(id=2, codigo="reja", nombre="Reja"),
                ]
            )
            db.flush()
            db.add_all(
                [
                    _calculo(1, "Portón corredizo", "REF-001", date(2026, 1, 10), "en_cotizacion"),
                    _calculo(2, "Reja frente", "REF-002", date(2026, 2, 5), "terminado"),
                    _calculo(3, "Baranda escalera", "OBRA-99", date(2026, 2, 5), "rechazado"),
                ]
            )
            db.flush()
            # El 2 tiene dos rejas y un portón, tres estimaciones y horas en dos ítems.
            db.add_all([_item(1, 1, 1, 1), _item(2, 2, 1, 2), _item(3, 2, 2, 2), _item(4, 2, 3, 1)])
            db.flush()
            db.add_all(
                [
                    _estimacion(1, 2, 20, es_definitiva=True),
                    _estimacion(2, 2, 30),
                    _estimacion(3, 2, 99, tipo="retroactiva", es_definitiva=True),
                    _estimacion(4, 1, 5),
                    _estimacion(5, 1, 7, horas_ajustadas=8, motivo_ajuste="Acceso difícil"),
                    _horas(2, 1, "8.5"),
                    _horas(2, 2, "4"),
                    _horas(3, 1, "2"),
                ]
            )

        def _get_db():
            with sesion() as db:
                yield db

        app.dependency_overrides[get_db] = _get_db
        with TestClient(app) as cliente:
            yield cliente
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        with admin.begin() as conexion:
            conexion.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
        admin.dispose()


def _ids(client, **params):
    respuesta = client.get(URL, params=params)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["total"] == len(datos["items"])
    return [fila["id"] for fila in datos["items"]]


def test_paginado_y_orden(client):
    datos = client.get(URL, params={"page": 1, "size": 2}).json()
    assert (datos["total"], datos["page"], datos["size"]) == (3, 1, 2)
    assert [fila["id"] for fila in datos["items"]] == [3, 2]
    fuera = client.get(URL, params={"page": 3, "size": 2}).json()
    assert (fuera["total"], fuera["items"]) == (3, [])


def test_tipos_y_horas_de_cada_fila(client):
    filas = {fila["id"]: fila for fila in client.get(URL).json()["items"]}
    # Definitiva antes que la última, y nunca la retroactiva. Las horas no se multiplican
    # por la cantidad de ítems.
    assert filas[2]["tipos_trabajo"] == ["Portón", "Reja"]
    assert Decimal(filas[2]["horas_estimadas"]) == 20
    assert Decimal(filas[2]["horas_reales"]) == Decimal("14.5")
    # Sin definitiva: la última, con el total que ajustó el cliente.
    assert Decimal(filas[1]["horas_estimadas"]) == 8
    assert filas[1]["horas_reales"] is None
    assert (filas[3]["tipos_trabajo"], filas[3]["horas_estimadas"]) == ([], None)


@pytest.mark.parametrize(
    ("filtros", "ids"),
    [
        ({"estado": "terminado"}, [2]),
        ({"estado": "terminado,rechazado"}, [3, 2]),
        ({"fecha": "2026-02-05"}, [3, 2]),
        ({"fecha_desde": "2026-02-05"}, [3, 2]),
        ({"fecha_hasta": "2026-01-10"}, [1]),
        ({"fecha_desde": "2026-01-11", "fecha_hasta": "2026-02-04"}, []),
        ({"tipo_trabajo": "Portón"}, [2, 1]),
        ({"tipo_trabajo": "Portón", "estado": "en_cotizacion"}, [1]),
        ({"tipo_trabajo": "No existe"}, []),
        ({"q": "porton"}, [1]),
        ({"q": "obra-99"}, [3]),
        ({"q": "  "}, [3, 2, 1]),
        # "%" y "_" son comodines de SQL: se buscan como texto.
        ({"q": "%"}, []),
        ({"q": "_"}, []),
    ],
)
def test_filtros(client, filtros, ids):
    assert _ids(client, **filtros) == ids


def test_conteo_por_estado_ignora_solo_el_filtro_de_estado(client):
    datos = client.get(URL, params={"estado": "terminado", "fecha": "2026-02-05"}).json()
    assert datos["total"] == 1
    assert datos["conteo_por_estado"] == {
        "en_cotizacion": 0,
        "aprobado": 0,
        "en_curso": 0,
        "terminado": 1,
        "rechazado": 1,
    }


@pytest.mark.parametrize(
    "consulta",
    [
        "page=0",
        "page=999999999",
        "size=101",
        "estado=inventado",
        "estado=terminado,inventado",
        "fecha_desde=ayer",
        "q=ab%00cd",
        "tipo_trabajo=ab%00cd",
    ],
)
def test_parametros_invalidos_devuelven_422(client, consulta):
    assert client.get(f"{URL}?{consulta}").status_code == 422
