from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.session import get_db
from app.main import app


def _cliente_con_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # DDL mínimo para evitar tipos/checks específicos de Postgres en otros modelos.
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE usuario (id INTEGER PRIMARY KEY, nombre VARCHAR(80) NOT NULL, "
                "cedula VARCHAR(8) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL, "
                "activo BOOLEAN NOT NULL DEFAULT 1, creado_en DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE tipo_trabajo (id INTEGER PRIMARY KEY, codigo VARCHAR(30) NOT NULL "
                "UNIQUE, nombre VARCHAR(80) NOT NULL UNIQUE, activo BOOLEAN NOT NULL DEFAULT 1)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE calculo (id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL "
                "REFERENCES usuario(id), nombre VARCHAR(120) NOT NULL, referencia VARCHAR(60), "
                "fecha DATE NOT NULL, estado VARCHAR(20) NOT NULL, origen VARCHAR(20) NOT NULL, "
                "distancia_km NUMERIC(10,2), creado_en DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE item ("
                "id INTEGER PRIMARY KEY, "
                "calculo_id INTEGER NOT NULL REFERENCES calculo(id), "
                "nro_item INTEGER NOT NULL, "
                "tipo_trabajo_id INTEGER NOT NULL REFERENCES tipo_trabajo(id), "
                "nombre VARCHAR(120) NOT NULL, "
                "cantidad INTEGER NOT NULL DEFAULT 1, "
                "ancho_m NUMERIC(10,2), alto_m NUMERIC(10,2), "
                "complejidad VARCHAR(20) NOT NULL DEFAULT 'intermedio', "
                "proceso_soldadura VARCHAR(20), tipo_cordon VARCHAR(20), "
                "terminacion VARCHAR(30), tercerizado TEXT DEFAULT '[]', "
                "caracteristicas TEXT DEFAULT '{}', "
                "lleva_colocacion BOOLEAN NOT NULL DEFAULT 0, "
                "altura_colocacion_m NUMERIC(10,2), peso_kg NUMERIC(10,2), "
                "metros_perfil NUMERIC(10,2), cantidad_barras INTEGER, "
                "m2_chapa NUMERIC(10,2), superficie_m2 NUMERIC(10,2), "
                "n_cortes INTEGER, perforaciones INTEGER, uniones INTEGER, "
                "metros_soldadura NUMERIC(10,2), cant_herrajes INTEGER, "
                "anclajes INTEGER, herrajes_por_subfamilia TEXT DEFAULT '{}', "
                "uniones_manual BOOLEAN NOT NULL DEFAULT 0, "
                "registro_completo BOOLEAN NOT NULL DEFAULT 0, "
                "UNIQUE(calculo_id, nro_item))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE tarea (id INTEGER PRIMARY KEY, nombre VARCHAR(60) NOT NULL UNIQUE, "
                "rubro VARCHAR(20) NOT NULL, activa BOOLEAN NOT NULL DEFAULT 1)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE rol (id INTEGER PRIMARY KEY, nombre VARCHAR(40) NOT NULL UNIQUE, "
                "activo BOOLEAN NOT NULL DEFAULT 1)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE registro_horas (item_id INTEGER NOT NULL REFERENCES item(id), "
                "nro_registro INTEGER NOT NULL, tarea_id INTEGER REFERENCES tarea(id), "
                "rol_id INTEGER REFERENCES rol(id), horas NUMERIC(10,2) NOT NULL, "
                "fecha DATE NOT NULL, fuente VARCHAR(20) NOT NULL DEFAULT 'manual', "
                "es_medido BOOLEAN NOT NULL DEFAULT 1, "
                "registrado_en DATETIME DEFAULT CURRENT_TIMESTAMP, notas TEXT, "
                "PRIMARY KEY (item_id, nro_registro), CHECK (horas > 0), "
                "CHECK (nro_registro > 0))"
            )
        )

    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), SessionLocal, engine


def _seed(SessionLocal):
    with SessionLocal() as db:
        db.execute(
            text(
                "INSERT INTO usuario (id, nombre, cedula, password_hash, activo) "
                "VALUES (1, 'Usuario Demo', '12345672', 'x', 1)"
            )
        )
        db.execute(
            text(
                "INSERT INTO tipo_trabajo (id, codigo, nombre, activo) "
                "VALUES (1, 'porton', 'Portón', 1)"
            )
        )
        db.execute(
            text(
                "INSERT INTO calculo (id, usuario_id, nombre, referencia, fecha, estado, origen) "
                "VALUES (1, 1, 'Portón corredizo', 'REF-001', '2026-01-10', "
                "'en_cotizacion', 'manual')"
            )
        )
        db.execute(
            text(
                "INSERT INTO item (id, calculo_id, nro_item, tipo_trabajo_id, nombre, "
                "cantidad, complejidad) VALUES (10, 1, 1, 1, 'Hoja principal', 1, 'intermedio')"
            )
        )
        db.execute(
            text(
                "INSERT INTO item (id, calculo_id, nro_item, tipo_trabajo_id, nombre, "
                "cantidad, complejidad) VALUES (11, 1, 2, 1, 'Marco', 1, 'intermedio')"
            )
        )
        db.execute(
            text("INSERT INTO rol (id, nombre, activo) VALUES (1, 'oficial', 1), (2, 'peon', 1)")
        )
        db.execute(
            text(
                "INSERT INTO tarea (id, nombre, rubro, activa) "
                "VALUES (1, 'soldadura', 'taller', 1), (2, 'pintura', 'pintura', 1)"
            )
        )
        db.commit()


def _payload(**overrides):
    base = {
        "rol_id": 1,
        "tarea_id": 1,
        "horas": "2.50",
        "fecha": "2026-02-05",
        "fuente": "manual",
    }
    base.update(overrides)
    return base


def test_crear_registro_horas_ok():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/10/horas-reales", json=_payload())
        assert r.status_code == 201
        data = r.json()
        assert data["item_id"] == 10
        assert data["nro_registro"] == 1
        assert data["rol_id"] == 1
        assert data["tarea_id"] == 1
        assert Decimal(data["horas"]) == Decimal("2.50")
        assert data["fecha"] == "2026-02-05"
        assert data["fuente"] == "manual"
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_convierte_jornales_a_horas():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        # 1.5 jornales * 9 h/jornal = 13.5 horas
        r = client.post(
            "/api/v1/items/10/horas-reales",
            json={
                "rol_id": 1,
                "tarea_id": 1,
                "jornales": "1.5",
                "fecha": "2026-02-05",
                "fuente": "manual",
            },
        )
        assert r.status_code == 201
        assert Decimal(r.json()["horas"]) == Decimal("13.5")
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_sin_tarea_ok():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post(
            "/api/v1/items/10/horas-reales",
            json={"rol_id": 2, "horas": "1.00", "fecha": "2026-02-05", "fuente": "manual"},
        )
        assert r.status_code == 201
        assert r.json()["tarea_id"] is None
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_item_inexistente_404():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/999/horas-reales", json=_payload())
        assert r.status_code == 404
        assert r.json()["detail"] == "Ítem no encontrado"
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_rol_inexistente_404():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/10/horas-reales", json=_payload(rol_id=999))
        assert r.status_code == 404
        assert r.json()["detail"] == "Rol no encontrado"
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_horas_invalidas_422():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/10/horas-reales", json=_payload(horas="0"))
        assert r.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_listar_registros_por_calculo():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        # dos registros en ítem 10 y uno en ítem 11 (mismo cálculo)
        r1 = client.post("/api/v1/items/10/horas-reales", json=_payload(horas="1.00"))
        r2 = client.post("/api/v1/items/10/horas-reales", json=_payload(horas="2.00"))
        r3 = client.post("/api/v1/items/11/horas-reales", json=_payload(horas="3.00"))
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r3.status_code == 201

        r = client.get("/api/v1/calculos/1/horas-reales?page=1&size=10")
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 3
        assert [(i["item_id"], i["nro_registro"]) for i in data["items"]] == [
            (10, 1),
            (10, 2),
            (11, 1),
        ]
    finally:
        app.dependency_overrides.clear()


def test_listar_registros_calculo_inexistente_404():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.get("/api/v1/calculos/999/horas-reales")
        assert r.status_code == 404
        assert r.json()["detail"] == "Cálculo no encontrado"
    finally:
        app.dependency_overrides.clear()


def test_obtener_registro_horas():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        creado = client.post("/api/v1/items/10/horas-reales", json=_payload()).json()
        r = client.get(f"/api/v1/items/10/horas-reales/{creado['nro_registro']}")
        assert r.status_code == 200
        assert r.json()["nro_registro"] == 1
        assert r.json()["item_id"] == 10
    finally:
        app.dependency_overrides.clear()


def test_modificar_registro_horas():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        creado = client.post("/api/v1/items/10/horas-reales", json=_payload(horas="2.00")).json()
        r = client.put(
            f"/api/v1/items/10/horas-reales/{creado['nro_registro']}",
            json={"horas": "4.00", "notas": "ajuste"},
        )
        assert r.status_code == 200
        data = r.json()
        assert Decimal(data["horas"]) == Decimal("4.00")
        assert data["notas"] == "ajuste"
        # campos no enviados se mantienen
        assert data["rol_id"] == 1
    finally:
        app.dependency_overrides.clear()


def test_modificar_registro_inexistente_404():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.put("/api/v1/items/10/horas-reales/99", json={"horas": "1.00"})
        assert r.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_eliminar_registro_horas():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        creado = client.post("/api/v1/items/10/horas-reales", json=_payload()).json()
        r = client.delete(f"/api/v1/items/10/horas-reales/{creado['nro_registro']}")
        assert r.status_code == 204

        r2 = client.get(f"/api/v1/items/10/horas-reales/{creado['nro_registro']}")
        assert r2.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_eliminar_registro_inexistente_404():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.delete("/api/v1/items/10/horas-reales/99")
        assert r.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_horas_y_jornales_422():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post(
            "/api/v1/items/10/horas-reales",
            json={
                "rol_id": 1,
                "horas": "1.00",
                "jornales": "1",
                "fecha": "2026-02-05",
                "fuente": "manual",
            },
        )
        assert r.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_fuente_audio_no_se_persiste_hasta_confirmar():
    # El endpoint solo persiste cuando se lo confirma (POST). Una "transcripción"
    # no confirmada no debe llamar al endpoint: verificamos que sin POST no hay registros.
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.get("/api/v1/calculos/1/horas-reales")
        assert r.status_code == 200
        assert r.json()["total"] == 0

        # Al confirmar (POST) sí se guarda, marcando el origen.
        r2 = client.post(
            "/api/v1/items/10/horas-reales",
            json={"rol_id": 1, "horas": "2.00", "fecha": "2026-02-05", "fuente": "audio"},
        )
        assert r2.status_code == 201
        assert r2.json()["fuente"] == "audio"
        assert client.get("/api/v1/calculos/1/horas-reales").json()["total"] == 1
    finally:
        app.dependency_overrides.clear()


def test_calculo_terminado_o_rechazado_no_admite_cambios_409():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/10/horas-reales", json=_payload())
        assert r.status_code == 201
        for estado in ("terminado", "rechazado"):
            with SessionLocal() as db:
                db.execute(text("UPDATE calculo SET estado = :e WHERE id = 1"), {"e": estado})
                db.commit()
            assert client.post("/api/v1/items/10/horas-reales", json=_payload()).status_code == 409
            r = client.put("/api/v1/items/10/horas-reales/1", json={"horas": "3"})
            assert r.status_code == 409
            assert client.delete("/api/v1/items/10/horas-reales/1").status_code == 409
        assert client.get("/api/v1/calculos/1/horas-reales").json()["total"] == 1
    finally:
        app.dependency_overrides.clear()


def test_entradas_invalidas_dan_422_y_no_500():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        url = "/api/v1/items/10/horas-reales"
        assert client.post(url, json=_payload(notas="a\x00b")).status_code == 422
        assert client.post(url, json=_payload(notas="x" * 2001)).status_code == 422
        assert client.post(url, json=_payload(horas="123456789.00")).status_code == 422
        assert client.post(url, json=_payload(rol_id=2**31)).status_code == 422
        big = 2**31
        assert client.post(f"/api/v1/items/{big}/horas-reales", json=_payload()).status_code == 422
        assert client.get(f"/api/v1/calculos/{big}/horas-reales").status_code == 422
        assert client.get(f"/api/v1/items/10/horas-reales/{big}").status_code == 422
        assert client.delete(f"/api/v1/items/10/horas-reales/{big}").status_code == 422
        assert client.put(f"{url}/1", json={"notas": "a\x00"}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_crear_registro_sin_rol_ok():
    client, SessionLocal, _ = _cliente_con_db()
    _seed(SessionLocal)
    try:
        r = client.post("/api/v1/items/10/horas-reales", json=_payload(rol_id=None, tarea_id=None))
        assert r.status_code == 201
        assert r.json()["rol_id"] is None
    finally:
        app.dependency_overrides.clear()
