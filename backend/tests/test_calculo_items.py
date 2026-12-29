import threading
import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import Calculo, Material, TipoTrabajo, Usuario
from app.infrastructure.db.session import get_db
from app.main import app


@pytest.fixture
def ctx():
    """Esquema temporal con todas las tablas: no toca los datos reales."""
    esquema = f"test_items_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url, pool_size=10)

    @event.listens_for(engine, "connect")
    def _esquema(dbapi, _):
        cur = dbapi.cursor()
        cur.execute(f'SET search_path TO "{esquema}"')
        cur.close()

    Base.metadata.create_all(engine)
    sesion = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    ids = {}
    with sesion() as db:
        usuario = Usuario(nombre="Op", cedula="12345672", password_hash="x")
        db.add(usuario)
        db.flush()
        tipos = {c: TipoTrabajo(codigo=c, nombre=c.title()) for c in ("reja", "puerta", "escalera")}
        tipos["baranda"] = TipoTrabajo(codigo="baranda", nombre="Baranda", activo=False)
        mats = {
            "barra": Material(
                nombre="Ángulo",
                familia="perfil",
                unidad="barra",
                largo_barra_m=Decimal("6"),
                peso_kg_m=Decimal("2"),
            ),
            "chapa": Material(nombre="Chapa", familia="chapa", unidad="m2"),
            "pintura": Material(nombre="Pintura", familia="pintura", unidad="m2"),
            "cerrojo": Material(
                nombre="Cerrojo", familia="herraje", subfamilia="cierre", unidad="unidad"
            ),
            "bisagra": Material(
                nombre="Bisagra", familia="herraje", subfamilia="movimiento", unidad="unidad"
            ),
            "herraje_suelto": Material(nombre="Varios", familia="herraje", unidad="unidad"),
            "inactivo": Material(nombre="Viejo", familia="perfil", unidad="barra", activo=False),
        }
        calculos = {
            e: Calculo(usuario_id=usuario.id, nombre=e, fecha=date(2026, 12, 9), estado=e)
            for e in ("en_cotizacion", "aprobado", "terminado", "rechazado")
        }
        db.add_all([*tipos.values(), *mats.values(), *calculos.values()])
        db.commit()
        ids.update({k: v.id for k, v in {**tipos, **mats, **calculos}.items()})

    def override():
        with sesion() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client, ids, sesion
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
        admin.dispose()


def _item(ids, **kw):
    return {"tipo_trabajo_id": ids["reja"], "nombre": "Reja", **kw}


def _crear(client, ids, estado="en_cotizacion", **kw):
    return client.post(f"/api/v1/calculos/{ids[estado]}/items", json=_item(ids, **kw))


def test_crea_item_con_datos_manuales_y_defaults(ctx):
    client, ids, _ = ctx
    r = _crear(
        client,
        ids,
        ancho_m="3.00",
        alto_m="2.00",
        tipo_cordon="cordon_continuo",
        tercerizado=["plegado"],
        uniones=64,
        peso_kg="85.00",
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert (d["nro_item"], d["complejidad"], d["tercerizado"]) == (1, "intermedio", ["plegado"])
    assert d["uniones"] == 64 and Decimal(d["peso_kg"]) == Decimal("85")
    assert Decimal(d["superficie_m2"]) == Decimal("6") and d["m2_chapa"] is None
    assert _crear(client, ids).json()["nro_item"] == 2


def test_caracteristicas_validas_segun_tipo_real(ctx):
    client, ids, _ = ctx
    r = _crear(
        client,
        ids,
        tipo_trabajo_id=ids["puerta"],
        caracteristicas={"movimiento": "corredizo", "cantidad_hojas": 2, "tipo_hoja": "reja"},
    )
    assert r.status_code == 201
    assert r.json()["caracteristicas"]["movimiento"] == "corredizo"


@pytest.mark.parametrize(
    "tipo,carac",
    [
        ("puerta", {"movimiento": "volador"}),
        ("escalera", {"escalones": "abc"}),
        ("escalera", {"escalones": True}),
        ("escalera", {"escalones": -1}),
        ("escalera", {"escalones": 1.5}),
        ("escalera", {"escalones": 2**31}),
        ("escalera", {"movimiento": "batiente"}),  # clave de otro tipo
        ("reja", {"movimiento": "batiente"}),
        ("puerta", {"movimiento": ["batiente"]}),
        ("puerta", {"movimiento": "basculante"}),  # el portón sí, la puerta no
        ("puerta", {"tipo_hoja": "ciega_chapa_doble"}),  # ahora es ciega + chapa_doble
        ("puerta", {"chapa_doble": "si"}),
        ("puerta", {"pano_fijo": 1}),
        ("reja", {"separacion_cm": -1}),
        ("reja", {"separacion_cm": "12"}),
        ("reja", {"separacion_cm": True}),
        ("reja", {"fijacion": "pegada"}),
    ],
)
def test_caracteristicas_invalidas_422(ctx, tipo, carac):
    client, ids, _ = ctx
    assert _crear(client, ids, tipo_trabajo_id=ids[tipo], caracteristicas=carac).status_code == 422


def test_caracteristicas_si_no_y_decimales(ctx):
    client, ids, _ = ctx
    r = _crear(client, ids, caracteristicas={"separacion_cm": 12.5, "diseno": "cuadricula"})
    assert r.status_code == 201, r.text
    assert r.json()["caracteristicas"]["separacion_cm"] == 12.5
    r = _crear(
        client,
        ids,
        tipo_trabajo_id=ids["puerta"],
        caracteristicas={"chapa_doble": True, "pano_fijo": False, "tipo_hoja": "ciega"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["caracteristicas"]["chapa_doble"] is True


def test_movimiento_suelto_no_se_acepta(ctx):
    client, ids, _ = ctx
    assert _crear(client, ids, movimiento="corredizo").status_code == 422
    assert _crear(client, ids, cantidad_hojas=2).status_code == 422
    assert _crear(client, ids, tipo_trabajo_codigo="puerta").status_code == 422


@pytest.mark.parametrize(
    "extra",
    [
        {"proceso_soldadura": "x"},
        {"tipo_cordon": "continuo"},  # valor viejo
        {"terminacion": "esmalte"},  # valor viejo
        {"tipo_cordon": "x"},
        {"terminacion": "x"},
        {"tercerizado": "plegado"},
        {"tercerizado": ["x"]},
        {"complejidad": "borrador"},
        {"nombre": "a\x00b"},
        {"ancho_m": "1e30"},
        {"ancho_m": "NaN"},
        {"peso_kg": "-1"},
        {"cantidad": 2**31},
        {"cantidad": 0},
        {"uniones": 2**40},
        {"tipo_trabajo_id": 2**40},
    ],
)
def test_valores_invalidos_422(ctx, extra):
    client, ids, _ = ctx
    assert _crear(client, ids, **extra).status_code == 422


def test_ids_fuera_de_rango_y_recursos_inexistentes(ctx):
    client, ids, _ = ctx
    base = "/api/v1/calculos"
    assert client.post(f"{base}/{2**40}/items", json=_item(ids)).status_code == 422
    assert client.post(f"{base}/0/items", json=_item(ids)).status_code == 422
    assert client.post(f"{base}/99999/items", json=_item(ids)).status_code == 404
    assert _crear(client, ids, tipo_trabajo_id=99999).status_code == 404
    url = f"{base}/{ids['en_cotizacion']}/items/99999/materiales"
    assert client.post(url, json={"material_id": ids["barra"], "cantidad": "1"}).status_code == 404
    url = f"{base}/{ids['en_cotizacion']}/items/{2**40}/medidas"
    assert client.patch(url, json={}).status_code == 422


def test_inactivos_422(ctx):
    client, ids, _ = ctx
    assert _crear(client, ids, tipo_trabajo_id=ids["baranda"]).status_code == 422
    item = _crear(client, ids).json()
    url = f"/api/v1/calculos/{ids['en_cotizacion']}/items/{item['id']}/materiales"
    r = client.post(url, json={"material_id": ids["inactivo"], "cantidad": "1"})
    assert r.status_code == 422


@pytest.mark.parametrize("cantidad", ["0.001", "0", "-1", "1e30", "NaN"])
def test_cantidad_de_material_invalida_422(ctx, cantidad):
    client, ids, _ = ctx
    item = _crear(client, ids).json()
    url = f"/api/v1/calculos/{ids['en_cotizacion']}/items/{item['id']}/materiales"
    r = client.post(url, json={"material_id": ids["barra"], "cantidad": cantidad})
    assert r.status_code == 422


@pytest.mark.parametrize("estado", ["terminado", "rechazado"])
def test_calculo_cerrado_409(ctx, estado):
    client, ids, _ = ctx
    assert _crear(client, ids, estado=estado).status_code == 409
    cid = ids[estado]
    base = f"/api/v1/calculos/{cid}/items/1"
    mat = {"material_id": ids["barra"], "cantidad": "1"}
    assert client.post(f"{base}/materiales", json=mat).status_code == 409
    assert client.patch(f"{base}/medidas", json={"ancho_m": "1"}).status_code == 409


def test_calculo_aprobado_se_puede_modificar(ctx):
    client, ids, _ = ctx
    assert _crear(client, ids, estado="aprobado").status_code == 201


def test_materiales_derivan_y_respetan_lo_manual(ctx):
    client, ids, _ = ctx
    cid = ids["en_cotizacion"]
    item = _crear(
        client,
        ids,
        ancho_m="3",
        alto_m="2",
        m2_chapa="7.50",
        cantidad_barras=9,
        metros_perfil="40",
        cant_herrajes=4,
        peso_kg="85",
        uniones=64,
    ).json()
    url = f"/api/v1/calculos/{cid}/items/{item['id']}"
    # un material de pintura no aporta chapa, barras, metros ni herrajes
    r = client.post(f"{url}/materiales", json={"material_id": ids["pintura"], "cantidad": "4"})
    assert r.status_code == 201
    d = r.json()
    assert Decimal(d["m2_chapa"]) == Decimal("7.5") and d["cantidad_barras"] == 9
    assert Decimal(d["metros_perfil"]) == 40 and d["cant_herrajes"] == 4
    assert Decimal(d["peso_kg"]) == 85 and d["uniones"] == 64
    # PATCH vacío no toca nada
    r = client.patch(f"{url}/medidas", json={})
    assert r.status_code == 200 and Decimal(r.json()["superficie_m2"]) == Decimal("6")
    # 3 barras de 6 m: 18 m, 3 barras y 36 kg; la chapa aporta m2_chapa
    d = client.post(f"{url}/materiales", json={"material_id": ids["barra"], "cantidad": "3"}).json()
    assert (d["cantidad_barras"], Decimal(d["metros_perfil"]), Decimal(d["peso_kg"])) == (
        3,
        Decimal("18"),
        Decimal("36"),
    )
    d = client.post(f"{url}/materiales", json={"material_id": ids["chapa"], "cantidad": "5"}).json()
    assert Decimal(d["m2_chapa"]) == 5 and d["cant_herrajes"] == 4


def test_herrajes_por_subfamilia_y_uniones_derivadas(ctx):
    client, ids, _ = ctx
    cid = ids["en_cotizacion"]
    item = _crear(client, ids).json()
    url = f"/api/v1/calculos/{cid}/items/{item['id']}/materiales"
    for material, cantidad in (("cerrojo", "2"), ("bisagra", "4"), ("herraje_suelto", "1")):
        d = client.post(url, json={"material_id": ids[material], "cantidad": cantidad}).json()
    assert d["cant_herrajes"] == 7
    assert d["herrajes_por_subfamilia"] == {"cierre": 2, "movimiento": 4, "sin_subfamilia": 1}
    assert d["uniones"] == 6  # 7 piezas a unir menos una
    d = client.post(url, json={"material_id": ids["barra"], "cantidad": "3"}).json()
    assert d["uniones"] == 9  # se recalcula: 3 barras + 7 herrajes - 1


def test_uniones_explicitas_no_se_recalculan(ctx):
    client, ids, _ = ctx
    item = _crear(client, ids, uniones=64).json()
    url = f"/api/v1/calculos/{ids['en_cotizacion']}/items/{item['id']}/materiales"
    d = client.post(url, json={"material_id": ids["cerrojo"], "cantidad": "2"}).json()
    assert d["uniones"] == 64 and d["herrajes_por_subfamilia"] == {"cierre": 2}


def test_medida_parcial_no_borra_la_otra(ctx):
    client, ids, _ = ctx
    item = _crear(client, ids, ancho_m="3", alto_m="2", uniones=64, superficie_m2="9").json()
    url = f"/api/v1/calculos/{ids['en_cotizacion']}/items/{item['id']}/medidas"
    d = client.patch(url, json={"ancho_m": "4"}).json()
    assert Decimal(d["alto_m"]) == 2 and Decimal(d["superficie_m2"]) == 8 and d["uniones"] == 64


def test_altas_simultaneas_dan_nro_item_distintos(ctx):
    client, ids, sesion = ctx
    codigos = []

    def crear():
        codigos.append(_crear(client, ids).status_code)

    hilos = [threading.Thread(target=crear) for _ in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert codigos == [201] * 8
    with sesion() as db:
        from app.infrastructure.db.models import Item

        nros = sorted(db.scalars(select(Item.nro_item)))
    assert nros == list(range(1, 9))


def test_derivados_que_no_entran_en_la_base_dan_422(ctx):
    client, ids, _ = ctx
    assert _crear(client, ids, ancho_m="99999999", alto_m="2").status_code == 422
    item = _crear(client, ids).json()
    url = f"/api/v1/calculos/{ids['en_cotizacion']}/items/{item['id']}"
    r = client.post(f"{url}/materiales", json={"material_id": ids["barra"], "cantidad": "99999999"})
    assert r.status_code == 422
    assert (
        client.patch(f"{url}/medidas", json={"ancho_m": "99999999", "alto_m": "2"}).status_code
        == 422
    )
