from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.models import Material
from app.infrastructure.db.session import get_db
from app.main import app


@pytest.fixture
def client():
    """TestClient con SQLite en memoria: solo se crea la tabla `material` (sin Postgres)."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Material.__table__.create(engine)
    Sesion = sessionmaker(bind=engine, expire_on_commit=False)

    with Sesion() as db:
        db.add_all(
            [
                Material(
                    nombre="Caño cuadrado 40x40",
                    familia="perfil",
                    unidad="barra",
                    largo_barra_m=Decimal("6.00"),
                    peso_kg_m=Decimal("1.50"),
                    hueco=True,
                ),
                Material(
                    nombre="Planchuela 1 1/2",
                    familia="perfil",
                    unidad="barra",
                    largo_barra_m=Decimal("6.00"),
                    peso_kg_m=Decimal("1.00"),
                    hueco=False,
                ),
                Material(nombre="Chapa simple 1,25 mm", familia="chapa", unidad="m²"),
                Material(
                    nombre="Cerradura embutir",
                    familia="herraje",
                    subfamilia="cierre",
                    unidad="unidad",
                ),
                Material(nombre="Disco de corte", familia="insumo", unidad="unidad", activo=False),
            ]
        )
        db.commit()

    def get_db_test():
        with Sesion() as db:
            yield db

    app.dependency_overrides[get_db] = get_db_test
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_listar_devuelve_activos_con_datos_tecnicos(client):
    r = client.get("/api/v1/materiales")
    assert r.status_code == 200
    body = r.json()
    # 5 cargados, 1 inactivo (disco de corte) → 4; orden por familia y nombre
    assert body["total"] == 4
    assert (body["page"], body["size"]) == (1, 20)
    assert [m["nombre"] for m in body["items"]] == [
        "Chapa simple 1,25 mm",
        "Cerradura embutir",
        "Caño cuadrado 40x40",
        "Planchuela 1 1/2",
    ]
    cano = next(m for m in body["items"] if m["nombre"] == "Caño cuadrado 40x40")
    assert Decimal(cano["largo_barra_m"]) == Decimal("6.00")
    assert Decimal(cano["peso_kg_m"]) == Decimal("1.50")
    assert cano["hueco"] is True


def test_lista_trae_precio_nulo_si_no_se_cargo_y_no_expone_activo(client):
    material = client.get("/api/v1/materiales").json()["items"][0]
    assert material["precio"] is None
    assert "activo" not in material


def test_filtrar_por_familia(client):
    body = client.get("/api/v1/materiales", params={"familia": "perfil"}).json()
    assert body["total"] == 2
    assert {m["familia"] for m in body["items"]} == {"perfil"}


def test_buscar_por_nombre_sin_distinguir_mayusculas(client):
    body = client.get("/api/v1/materiales", params={"buscar": "PLANCHUELA"}).json()
    assert [m["nombre"] for m in body["items"]] == ["Planchuela 1 1/2"]


def test_buscar_trata_porcentaje_como_texto(client):
    assert client.get("/api/v1/materiales", params={"buscar": "%"}).json()["total"] == 0


def test_familia_y_busqueda_se_combinan(client):
    r = client.get("/api/v1/materiales", params={"familia": "perfil", "buscar": "caño"})
    assert [m["nombre"] for m in r.json()["items"]] == ["Caño cuadrado 40x40"]


def test_paginacion(client):
    body = client.get("/api/v1/materiales", params={"page": 2, "size": 3}).json()
    assert body["total"] == 4
    assert len(body["items"]) == 1
    assert (body["page"], body["size"]) == (2, 3)


def test_familia_invalida_422(client):
    assert client.get("/api/v1/materiales", params={"familia": "madera"}).status_code == 422


def test_size_fuera_de_rango_422(client):
    assert client.get("/api/v1/materiales", params={"size": 0}).status_code == 422


def test_entradas_que_darian_500_dan_422(client):
    # NUL en el texto y una página enorme romperían la consulta en Postgres.
    assert client.get("/api/v1/materiales", params={"buscar": "a\x00b"}).status_code == 422
    assert client.get("/api/v1/materiales", params={"page": 2**62}).status_code == 422


def test_buscar_en_blanco_no_filtra(client):
    assert client.get("/api/v1/materiales", params={"buscar": "   "}).json()["total"] == 4


# --- ABM (#64) ---
URL = "/api/v1/materiales"
NUEVO = {
    "nombre": 'Caño redondo 2"',
    "familia": "perfil",
    "unidad": "barra",
    "largo_barra_m": "6",
    "peso_kg_m": "3.5",
    "hueco": True,
}


def test_crear_devuelve_201_y_aparece_en_la_lista(client):
    r = client.post(URL, json=NUEVO)
    assert r.status_code == 201, r.text
    material = r.json()
    assert material["nombre"] == NUEVO["nombre"]
    assert Decimal(material["largo_barra_m"]) == 6
    assert client.get(f"{URL}/{material['id']}").json()["nombre"] == material["nombre"]
    assert client.get(URL, params={"familia": "perfil"}).json()["total"] == 3


def test_crear_nombre_repetido_entre_activos_da_409(client):
    assert client.post(URL, json={**NUEVO, "nombre": "Planchuela 1 1/2"}).status_code == 409


def test_crear_con_el_nombre_de_un_inactivo_se_permite(client):
    r = client.post(URL, json={"nombre": "Disco de corte", "familia": "insumo", "unidad": "unidad"})
    assert r.status_code == 201


@pytest.mark.parametrize(
    "cambio",
    [
        {"familia": "madera"},
        {"unidad": "litro"},
        {"peso_kg_m": "-1"},
        {"largo_barra_m": "-0.5"},
        {"peso_kg_m": "1e12"},
        {"nombre": ""},
        {"nombre": "   "},
        {"nombre": "x" * 121},
        {"nombre": "a\x00b"},
    ],
)
def test_crear_con_datos_invalidos_da_422(client, cambio):
    assert client.post(URL, json={**NUEVO, **cambio}).status_code == 422


def test_obtener_inexistente_da_404(client):
    assert client.get(f"{URL}/999").status_code == 404
    assert client.get(f"{URL}/{2**31}").status_code == 422


def test_editar_material(client):
    id = client.post(URL, json=NUEVO).json()["id"]
    r = client.put(f"{URL}/{id}", json={**NUEVO, "nombre": 'Caño redondo 2 1/2"', "peso_kg_m": "4"})
    assert r.status_code == 200
    assert r.json()["nombre"] == 'Caño redondo 2 1/2"'
    assert Decimal(r.json()["peso_kg_m"]) == 4


def test_editar_conservando_su_propio_nombre_no_da_409(client):
    id = client.post(URL, json=NUEVO).json()["id"]
    assert client.put(f"{URL}/{id}", json=NUEVO).status_code == 200


def test_editar_a_un_nombre_ocupado_da_409(client):
    id = client.post(URL, json=NUEVO).json()["id"]
    assert (
        client.put(f"{URL}/{id}", json={**NUEVO, "nombre": "Planchuela 1 1/2"}).status_code == 409
    )


def test_editar_inexistente_404_y_datos_invalidos_422(client):
    assert client.put(f"{URL}/999", json=NUEVO).status_code == 404
    id = client.post(URL, json=NUEVO).json()["id"]
    assert client.put(f"{URL}/{id}", json={**NUEVO, "unidad": "litro"}).status_code == 422


def test_baja_es_logica_y_sale_de_la_lista(client):
    id = client.post(URL, json=NUEVO).json()["id"]
    assert client.delete(f"{URL}/{id}").status_code == 200
    assert client.get(f"{URL}/{id}").status_code == 200  # sigue existiendo
    nombres = [m["nombre"] for m in client.get(URL).json()["items"]]
    assert NUEVO["nombre"] not in nombres


def test_baja_inexistente_da_404(client):
    assert client.delete(f"{URL}/999").status_code == 404


def test_crear_con_precio_y_leerlo(client):
    r = client.post(URL, json={**NUEVO, "precio": "12500.50"})
    assert r.status_code == 201, r.text
    assert Decimal(r.json()["precio"]) == Decimal("12500.50")
    assert Decimal(client.get(f"{URL}/{r.json()['id']}").json()["precio"]) == Decimal("12500.50")


def test_crear_sin_precio_queda_nulo(client):
    assert client.post(URL, json=NUEVO).json()["precio"] is None


def test_editar_precio_y_volver_a_nulo(client):
    id = client.post(URL, json=NUEVO).json()["id"]
    assert Decimal(client.put(f"{URL}/{id}", json={**NUEVO, "precio": 7}).json()["precio"]) == 7
    assert client.put(f"{URL}/{id}", json={**NUEVO, "precio": None}).json()["precio"] is None


@pytest.mark.parametrize("precio", ["-1", "1.234", "1e12", "abc"])
def test_precio_invalido_da_422(client, precio):
    assert client.post(URL, json={**NUEVO, "precio": precio}).status_code == 422


def test_precio_cero_se_permite(client):
    assert client.post(URL, json={**NUEVO, "precio": "0"}).status_code == 201
