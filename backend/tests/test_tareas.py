URL = "/api/v1/tareas"


def crear(client, nombre, rubro="taller"):
    r = client.post(URL, json={"nombre": nombre, "rubro": rubro})
    assert r.status_code == 201, r.text
    return r.json()


def test_listar_rubros(client):
    r = client.get("/api/v1/rubros")
    assert r.json() == ["taller", "pintura", "colocacion", "traslado"]


def test_crear_y_consultar_tarea(client):
    corte = crear(client, "corte")
    pintura = crear(client, "pintura", "pintura")
    assert corte == {"id": corte["id"], "nombre": "corte", "rubro": "taller", "activa": True}
    assert client.get(f"{URL}/{corte['id']}").json() == corte
    assert [t["nombre"] for t in client.get(URL).json()] == ["corte", "pintura"]
    assert pintura["rubro"] == "pintura"


def test_filtrar_por_rubro(client):
    crear(client, "corte")
    crear(client, "pintura", "pintura")
    r = client.get(URL, params={"rubro": "pintura"})
    assert [t["nombre"] for t in r.json()] == ["pintura"]
    assert client.get(URL, params={"rubro": "nada"}).status_code == 422


def test_rubro_invalido_o_nombre_malo_da_422(client):
    assert client.post(URL, json={"nombre": "x", "rubro": "nada"}).status_code == 422
    assert client.post(URL, json={"nombre": "", "rubro": "taller"}).status_code == 422
    assert client.post(URL, json={"nombre": "corte"}).status_code == 422
    # Más largo que la columna (60) o con NUL: sin tope la base daría 500.
    assert client.post(URL, json={"nombre": "x" * 61, "rubro": "taller"}).status_code == 422
    assert client.post(URL, json={"nombre": "a\x00b", "rubro": "taller"}).status_code == 422


def test_nombre_repetido_da_409(client):
    crear(client, "corte")
    assert client.post(URL, json={"nombre": "corte", "rubro": "pintura"}).status_code == 409


def test_modificar_nombre_y_rubro(client):
    t = crear(client, "pintado")
    r = client.put(f"{URL}/{t['id']}", json={"nombre": "pintura", "rubro": "pintura"})
    assert r.status_code == 200
    assert (r.json()["nombre"], r.json()["rubro"]) == ("pintura", "pintura")


def test_renombrar_a_nombre_ocupado_da_409(client):
    crear(client, "corte")
    t = crear(client, "pulido")
    r = client.put(f"{URL}/{t['id']}", json={"nombre": "corte", "rubro": "taller"})
    assert r.status_code == 409


def test_tarea_inexistente_da_404_e_id_enorme_da_422(client):
    body = {"nombre": "x", "rubro": "taller"}
    assert client.get(f"{URL}/99").status_code == 404
    assert client.put(f"{URL}/99", json=body).status_code == 404
    assert client.delete(f"{URL}/99").status_code == 404
    assert client.get(f"{URL}/{2**31}").status_code == 422


def test_desactivar_no_borra_la_tarea(client):
    t = crear(client, "corte")
    r = client.delete(f"{URL}/{t['id']}")
    assert r.status_code == 200
    assert r.json()["activa"] is False
    assert client.get(URL).json() == []
    assert len(client.get(URL, params={"incluir_inactivas": True}).json()) == 1
    assert client.get(f"{URL}/{t['id']}").status_code == 200
