import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Lleva,
    Material,
    Referencia,
    RegistroHoras,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import get_db
from app.main import app


def _crear_esquema() -> str:
    esquema = f"test_hu12_{uuid.uuid4().hex[:10]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'CREATE SCHEMA "{esquema}"'))
    admin.dispose()
    return esquema


def _borrar_esquema(esquema: str) -> None:
    admin = create_engine(settings.database_url)
    with admin.begin() as conexion:
        conexion.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
    admin.dispose()


@pytest.fixture()
def client() -> tuple[TestClient, sessionmaker]:
    esquema = _crear_esquema()
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _usar_esquema(conexion_dbapi, _registro):
        cursor = conexion_dbapi.cursor()
        cursor.execute(f'SET search_path TO "{esquema}"')
        cursor.close()

    tablas = [
        Usuario.__table__,
        TipoTrabajo.__table__,
        Calculo.__table__,
        Material.__table__,
        Tarea.__table__,
        Rol.__table__,
        ReglaTiempo.__table__,
        Item.__table__,
        Lleva.__table__,
        RegistroHoras.__table__,
        Estimacion.__table__,
        DetalleEstimacion.__table__,
        Referencia.__table__,
    ]
    for t in tablas:
        t.create(engine)

    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client, TestingSession
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        _borrar_esquema(esquema)


def _sembrar_base(db: Session):
    usuario = Usuario(nombre="Usuario Demo", cedula="12345672", password_hash="x", activo=True)
    tipo = TipoTrabajo(codigo="porton", nombre="Portón", activo=True)
    material = Material(nombre="Tubo 40x40", familia="perfil", unidad="barra", activo=True)
    tarea = Tarea(nombre="armar/soldar", rubro="taller", activa=True)
    rol = Rol(nombre="oficial", activo=True)
    db.add_all([usuario, tipo, material, tarea, rol])
    db.flush()

    calculo = Calculo(
        usuario_id=usuario.id,
        nombre="Portón frente",
        referencia="COT-1",
        fecha=date(2026, 12, 10),
        estado="en_cotizacion",
        origen="manual",
        distancia_km=Decimal("5.0"),
    )
    db.add(calculo)
    db.flush()

    item = Item(
        calculo_id=calculo.id,
        nro_item=1,
        tipo_trabajo_id=tipo.id,
        nombre="Hoja principal",
        cantidad=1,
        complejidad="intermedio",
        caracteristicas={"movimiento": "corredizo"},
        tercerizado=[],
        n_cortes=4,
        uniones=10,
        metros_soldadura=Decimal("3.5"),
    )
    db.add(item)
    db.flush()
    db.add(Lleva(item_id=item.id, material_id=material.id, cantidad=Decimal("2")))
    return {
        "usuario": usuario,
        "tipo": tipo,
        "material": material,
        "tarea": tarea,
        "rol": rol,
        "calculo": calculo,
        "item": item,
    }


def test_get_calculo_inexistente_404(client):
    test_client, _ = client
    r = test_client.get("/api/v1/calculos/999999")
    assert r.status_code == 404


def test_get_calculo_detalle_sin_estimacion(client):
    test_client, SessionLocal = client
    with SessionLocal() as db:
        base = _sembrar_base(db)
        db.commit()
        calculo_id = base["calculo"].id

    r = test_client.get(f"/api/v1/calculos/{calculo_id}")
    assert r.status_code == 200
    data = r.json()
    assert data["id"] == calculo_id
    assert data["estado"] == "en_cotizacion"
    assert len(data["items"]) == 1
    assert data["items"][0]["nro_item"] == 1
    assert data["items"][0]["tipo_trabajo"]["nombre"] == "Portón"
    assert data["items"][0]["horas_sugeridas"] is None
    assert data["items"][0]["horas_reales"] is None
    assert data["items"][0]["materiales"][0]["nombre"] == "Tubo 40x40"
    assert data["ultima_estimacion"] is None
    assert data["horas_reales"] == []


def test_get_calculo_con_estimacion_reglas_y_horas_reales(client):
    test_client, SessionLocal = client
    with SessionLocal() as db:
        base = _sembrar_base(db)
        regla = ReglaTiempo(
            tarea_id=base["tarea"].id,
            se_cuenta_por="uniones",
            condicion=None,
            preparacion_min=Decimal("10"),
            min_oficial=Decimal("5"),
            min_medio_oficial=Decimal("0"),
            min_peon=Decimal("0"),
            activa=True,
        )
        if hasattr(ReglaTiempo, "estado_medicion"):
            regla.estado_medicion = "a validar"
        db.add(regla)
        # Otra regla de la misma tarea que no se aplicó: la ficha no la muestra.
        db.add(ReglaTiempo(tarea_id=base["tarea"].id, se_cuenta_por="unidad", min_oficial=3))
        db.flush()

        est = Estimacion(
            calculo_id=base["calculo"].id,
            creado_en=datetime(2026, 12, 10, 10, 0, 0),
            margen_error_pct=Decimal("10"),
            tipo="original",
            es_definitiva=True,
            version_reglas="v1",
            metodo="reglas",
            aviso="No se usó k-NN: no hay trabajos comparables.",
            confianza="por_parametros",
            horas_min=Decimal("0.9"),
            horas_max=Decimal("1.1"),
            total_horas=Decimal("1.0"),
        )
        db.add(est)
        db.flush()
        db.add(
            DetalleEstimacion(
                estimacion_id=est.id,
                item_id=base["item"].id,
                tarea_id=base["tarea"].id,
                rol_id=base["rol"].id,
                regla_id=regla.id,
                horas_reglas=Decimal("1.0"),
                factor_analogia=None,
                horas_sugeridas=Decimal("1.0"),
                horas_ajustadas=None,
                horas_min=Decimal("0.9"),
                horas_max=Decimal("1.1"),
                metodo="reglas",
            )
        )
        db.add(
            RegistroHoras(
                item_id=base["item"].id,
                nro_registro=1,
                tarea_id=base["tarea"].id,
                rol_id=base["rol"].id,
                horas=Decimal("1.5"),
                fecha=date(2026, 12, 11),
                fuente="manual",
                es_medido=True,
                notas="cuaderno",
            )
        )
        db.commit()
        calculo_id = base["calculo"].id

    r = test_client.get(f"/api/v1/calculos/{calculo_id}")
    assert r.status_code == 200
    data = r.json()
    est = data["ultima_estimacion"]
    assert est["metodo"] == "reglas"
    assert "No se usó k-NN" in (est["aviso"] or "")
    assert est["horas_ajustadas"] is None and est["motivo_ajuste"] is None
    assert len(est["detalles"]) == 1
    det = est["detalles"][0]
    assert det["tarea_nombre"] == "armar/soldar"
    assert det["rol_nombre"] == "oficial"
    assert float(det["horas_sugeridas"]) == 1.0
    assert det["regla_id"] == est["reglas_aplicadas"][0]["id"]
    assert len(est["reglas_aplicadas"]) == 1
    assert est["reglas_aplicadas"][0]["se_cuenta_por"] == "uniones"
    assert est["referencias_knn"] == []
    assert len(data["horas_reales"]) == 1
    assert data["horas_reales"][0]["tarea_nombre"] == "armar/soldar"
    assert float(data["horas_reales"][0]["horas"]) == 1.5
    item = data["items"][0]
    assert (float(item["horas_sugeridas"]), item["horas_ajustadas"]) == (1.0, None)
    assert float(item["horas_reales"]) == 1.5


def test_get_calculo_con_knn_referencias(client):
    test_client, SessionLocal = client
    with SessionLocal() as db:
        base = _sembrar_base(db)
        # item histórico en otro cálculo terminado
        calc_hist = Calculo(
            usuario_id=base["usuario"].id,
            nombre="Portón viejo",
            fecha=date(2025, 1, 1),
            estado="terminado",
            origen="manual",
        )
        db.add(calc_hist)
        db.flush()
        item_hist = Item(
            calculo_id=calc_hist.id,
            nro_item=1,
            tipo_trabajo_id=base["tipo"].id,
            nombre="Hoja histórica",
            cantidad=1,
            complejidad="intermedio",
            caracteristicas={},
            tercerizado=[],
            registro_completo=True,
        )
        db.add(item_hist)
        db.flush()

        est = Estimacion(
            calculo_id=base["calculo"].id,
            creado_en=datetime(2026, 12, 10, 10, 0, 0),
            margen_error_pct=Decimal("10"),
            tipo="original",
            es_definitiva=True,
            version_reglas="v1",
            version_modelo="knn-v1",
            metodo="reglas_knn",
            aviso=None,
            confianza="media",
            total_horas=Decimal("2.0"),
        )
        db.add(est)
        db.flush()
        db.add(
            DetalleEstimacion(
                estimacion_id=est.id,
                item_id=base["item"].id,
                tarea_id=base["tarea"].id,
                rol_id=base["rol"].id,
                horas_reglas=Decimal("1.0"),
                factor_analogia=Decimal("1.2"),
                horas_sugeridas=Decimal("1.2"),
                metodo="reglas_knn",
            )
        )
        db.add(
            Referencia(
                estimacion_id=est.id,
                item_id=base["item"].id,
                item_historico_id=item_hist.id,
                similitud=Decimal("0.93"),
                ratio=Decimal("1.1"),
                posicion=1,
            )
        )
        db.commit()
        calculo_id = base["calculo"].id

    r = test_client.get(f"/api/v1/calculos/{calculo_id}")
    assert r.status_code == 200
    est = r.json()["ultima_estimacion"]
    assert est["metodo"] == "reglas_knn"
    assert est["aviso"] is None
    assert est["reglas_aplicadas"] == []  # detalle sin regla guardada: no se inventan
    assert len(est["referencias_knn"]) == 1
    ref = est["referencias_knn"][0]
    assert ref["item_historico_nombre"] == "Hoja histórica"
    assert ref["calculo_historico_nombre"] == "Portón viejo"
    assert float(ref["similitud"]) == 0.93


def test_get_calculo_devuelve_la_ultima_estimacion_sin_n_mas_1(client):
    test_client, SessionLocal = client
    with SessionLocal() as db:
        base = _sembrar_base(db)
        # La 3 es la retroactiva que se guarda al cerrar: es la más nueva, pero no se muestra.
        for n, total in ((1, "1.0"), (2, "2.0"), (3, "3.0")):
            db.add(
                Estimacion(
                    calculo_id=base["calculo"].id,
                    creado_en=datetime(2026, 12, 10, 10, n, 0),
                    margen_error_pct=Decimal("10"),
                    tipo="retroactiva" if n == 3 else "original",
                    es_definitiva=n == 2,
                    version_reglas="v1",
                    metodo="reglas",
                    confianza="por_parametros",
                    total_horas=Decimal(total),
                )
            )
        db.commit()
        calculo_id = base["calculo"].id
        bind = db.get_bind()

    consultas = []
    event.listen(bind, "before_cursor_execute", lambda *a: consultas.append(a[2]))

    def pedir() -> dict:
        consultas.clear()
        r = test_client.get(f"/api/v1/calculos/{calculo_id}")
        assert r.status_code == 200
        return r.json()

    data = pedir()
    assert float(data["ultima_estimacion"]["total_horas"]) == 2.0
    assert data["ultima_estimacion"]["detalles"] == []
    con_un_item = len(consultas)

    with SessionLocal() as db:
        item0 = db.query(Item).filter_by(calculo_id=calculo_id).one()
        mat = db.query(Material).one()
        for n in range(2, 7):
            item = Item(
                calculo_id=calculo_id,
                nro_item=n,
                tipo_trabajo_id=item0.tipo_trabajo_id,
                nombre=f"Item {n}",
                tercerizado=[],
                caracteristicas={},
            )
            db.add(item)
            db.flush()
            db.add(Lleva(item_id=item.id, material_id=mat.id, cantidad=Decimal("1")))
            db.add(
                RegistroHoras(
                    item_id=item.id, nro_registro=1, horas=Decimal("1"), fecha=date(2026, 12, 11)
                )
            )
        db.commit()

    data = pedir()
    assert len(data["items"]) == 6 and len(data["horas_reales"]) == 5
    assert len(consultas) == con_un_item
