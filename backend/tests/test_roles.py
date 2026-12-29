URL = "/api/v1/roles"


def crear(client, nombre="oficial"):
    r = client.post(URL, json={"nombre": nombre})
    assert r.status_code == 201, r.text
    return r.json()


def test_crear_y_consultar_rol(client):
    rol = crear(client)
    assert rol == {"id": rol["id"], "nombre": "oficial", "activo": True}
    assert client.get(f"{URL}/{rol['id']}").json() == rol
    assert client.get(URL).json() == [rol]


def test_nombre_repetido_da_409(client):
    crear(client)
    assert client.post(URL, json={"nombre": "oficial"}).status_code == 409


def test_validaciones_de_entrada(client):
    assert client.post(URL, json={"nombre": "  "}).status_code == 422
    # Más largo que la columna (40) o con NUL: sin tope la base daría 500.
    assert client.post(URL, json={"nombre": "x" * 41}).status_code == 422
    assert client.post(URL, json={"nombre": "a\x00b"}).status_code == 422


def test_rol_inexistente_da_404(client):
    assert client.get(f"{URL}/99").status_code == 404
    assert client.put(f"{URL}/99", json={"nombre": "x"}).status_code == 404
    assert client.delete(f"{URL}/99").status_code == 404
    assert client.get(f"{URL}/{2**31}").status_code == 422


def test_renombrar_rol(client):
    rol = crear(client)
    r = client.put(f"{URL}/{rol['id']}", json={"nombre": "oficial 1ra"})
    assert r.status_code == 200
    assert r.json()["nombre"] == "oficial 1ra"


def test_renombrar_a_un_nombre_ocupado_da_409(client):
    crear(client, "oficial")
    peon = crear(client, "peón")
    assert client.put(f"{URL}/{peon['id']}", json={"nombre": "oficial"}).status_code == 409


def test_desactivar_no_borra_el_rol(client):
    rol = crear(client)
    r = client.delete(f"{URL}/{rol['id']}")
    assert r.status_code == 200
    assert r.json()["activo"] is False

    assert client.get(URL).json() == []
    assert [x["id"] for x in client.get(URL, params={"incluir_inactivos": True}).json()] == [
        rol["id"]
    ]
