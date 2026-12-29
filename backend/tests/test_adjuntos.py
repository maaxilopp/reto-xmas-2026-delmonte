from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.archivos import get_almacenamiento
from app.core.config import settings
from app.domain.almacenamiento import ArchivoNoEncontradoError
from app.infrastructure.almacenamiento import AlmacenamientoBucketLocal
from app.infrastructure.db.models import Archivo, Calculo, Procesamiento, Usuario
from app.infrastructure.db.session import get_db
from app.main import app

URL = "/api/v1/calculos"
JPEG = b"\xff\xd8\xff\xe0"
PNG = b"\x89PNG\r\n\x1a\n"
HEIC = b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00mif1heic"


@pytest.fixture
def api_con_adjuntos(tmp_path, monkeypatch):
    motor = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Usuario.__table__.create(motor)
    Calculo.__table__.create(motor)
    Archivo.__table__.create(motor)
    Procesamiento.__table__.create(motor)
    sesion = sessionmaker(motor, expire_on_commit=False)
    with sesion.begin() as db:
        db.add(Usuario(id=1, nombre="Usuario", cedula="12345672", password_hash="test"))
        db.flush()
        for id_calculo in (1, 2):
            db.add(
                Calculo(
                    id=id_calculo,
                    usuario_id=1,
                    nombre=f"Obra {id_calculo}",
                    fecha=date(2026, 12, 12),
                )
            )
    monkeypatch.setattr(settings, "almacenamiento_max_bytes", 64)
    almacen = AlmacenamientoBucketLocal(
        ruta_base=str(tmp_path),
        secreto_firma="secreto-para-tests",
        max_bytes=64,
    )

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    monkeypatch.setitem(app.dependency_overrides, get_almacenamiento, lambda: almacen)
    try:
        with TestClient(app, raise_server_exceptions=False) as cliente:
            yield cliente, sesion, almacen
    finally:
        motor.dispose()


@pytest.mark.parametrize(
    ("nombre", "mime_enviado", "contenido", "mime_esperado", "tipo"),
    [
        ("foto.jpg", "image/jpeg", JPEG, "image/jpeg", "foto"),
        ("foto.png", "image/png", PNG, "image/png", "foto"),
        ("foto.heic", "application/octet-stream", HEIC, "image/heic", "foto"),
        ("plano.pdf", "application/pdf", b"%PDF-1.4", "application/pdf", "otro"),
    ],
)
def test_asocia_consulta_y_descarga_adjunto(
    api_con_adjuntos, nombre, mime_enviado, contenido, mime_esperado, tipo
):
    cliente, sesion, _ = api_con_adjuntos
    url = f"{URL}/1/archivos"
    respuesta = cliente.post(url, files={"archivo": (nombre, contenido, mime_enviado)})
    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["calculo_id"] == 1
    assert datos["nombre_original"] == nombre
    assert datos["mime"] == mime_esperado
    assert datos["tipo"] == tipo
    assert datos["tamano_bytes"] == len(contenido)
    assert datetime.fromisoformat(datos["subido_en"])

    with sesion() as db:
        guardado = db.get(Archivo, datos["id"])
        assert guardado is not None
        assert guardado.calculo_id == 1
        assert guardado.mime == mime_esperado

    listado = cliente.get(url)
    assert listado.status_code == 200
    assert listado.json() == [
        {k: v for k, v in datos.items() if k not in {"expira_en", "url_descarga_firmada"}}
    ]
    assert cliente.get(f"{URL}/2/archivos").json() == []
    url_relativa = f"{datos['id']}/url-descarga"
    assert cliente.get(f"{URL}/2/archivos/{url_relativa}").status_code == 404
    respuesta_url = cliente.get(f"{url}/{url_relativa}")
    assert respuesta_url.status_code == 200
    descarga = cliente.get(respuesta_url.json()["url_descarga_firmada"])
    assert descarga.status_code == 200
    assert descarga.content == contenido


@pytest.mark.parametrize(
    ("calculo_id", "nombre", "contenido", "mime", "status"),
    [
        (99, "foto.png", PNG, "image/png", 404),
        (1, "pesado.pdf", b"x" * 65, "application/pdf", 413),
        (1, "foto.png", b"contenido de otro tipo", "image/png", 415),
        (1, "foto.jpg", PNG, "image/png", 415),
        (1, "archivo.exe", b"MZ", "application/octet-stream", 415),
        (1, "archivo.pdf", b"MZ ejecutable", "application/pdf", 415),
        (1, "archivo.pdf", b"texto plano", "application/pdf", 415),
    ],
)
def test_carga_invalida_no_guarda_nada(
    api_con_adjuntos, calculo_id, nombre, contenido, mime, status
):
    cliente, sesion, almacen = api_con_adjuntos
    respuesta = cliente.post(
        f"{URL}/{calculo_id}/archivos", files={"archivo": (nombre, contenido, mime)}
    )
    assert respuesta.status_code == status
    with sesion() as db:
        assert db.scalars(select(Archivo)).all() == []
    assert list(almacen.objetos_dir.iterdir()) == []
    assert list(almacen.meta_dir.iterdir()) == []


def test_listado_de_calculo_inexistente_devuelve_404(api_con_adjuntos):
    cliente, _, _ = api_con_adjuntos
    assert cliente.get(f"{URL}/99/archivos").status_code == 404


def test_fallo_al_guardar_limpia_el_archivo(api_con_adjuntos, monkeypatch):
    cliente, sesion, almacen = api_con_adjuntos

    def fallar_commit(_db):
        raise RuntimeError("fallo simulado al guardar")

    monkeypatch.setattr(Session, "commit", fallar_commit)
    respuesta = cliente.post(f"{URL}/1/archivos", files={"archivo": ("foto.png", PNG, "image/png")})
    assert respuesta.status_code == 500
    with sesion() as db:
        assert db.scalars(select(Archivo)).all() == []
    assert list(almacen.objetos_dir.iterdir()) == []
    assert list(almacen.meta_dir.iterdir()) == []


def test_nombre_largo_entra_en_storage_key_de_255(api_con_adjuntos):
    cliente, sesion, _ = api_con_adjuntos
    respuesta = cliente.post(
        f"{URL}/1/archivos", files={"archivo": (f"{'a' * 250}.png", PNG, "image/png")}
    )
    assert respuesta.status_code == 201, respuesta.text
    with sesion() as db:
        assert len(db.get(Archivo, respuesta.json()["id"]).storage_key) <= 255


def test_ids_fuera_de_rango_dan_422(api_con_adjuntos):
    cliente, _, _ = api_con_adjuntos
    grande = 2**31
    assert cliente.get(f"{URL}/{grande}/archivos").status_code == 422
    assert cliente.get(f"{URL}/1/archivos/{grande}/url-descarga").status_code == 422
    envio = {"archivo": ("foto.png", PNG, "image/png")}
    assert cliente.post(f"{URL}/{grande}/archivos", files=envio).status_code == 422


def test_id_con_ruta_no_sale_del_bucket(api_con_adjuntos, tmp_path):
    cliente, _, almacen = api_con_adjuntos
    (tmp_path / "fuera.json").write_text("{}")
    (tmp_path / "fuera").write_bytes(b"x")
    for malo in ("..", "../fuera", "..\\fuera"):
        with pytest.raises(ArchivoNoEncontradoError):
            almacen.generar_url_descarga(malo)
    assert cliente.get("/api/v1/archivos/..%2Ffuera/url-descarga").status_code == 404


def _subir(cliente, calculo_id=1, **datos):
    return cliente.post(
        f"{URL}/{calculo_id}/archivos",
        files={"archivo": ("foto.png", PNG, "image/png")},
        data=datos,
    )


def test_categoria_por_defecto_es_adjunto_y_se_filtra(api_con_adjuntos):
    cliente, _, _ = api_con_adjuntos
    por_defecto = _subir(cliente)
    foto = _subir(cliente, categoria="foto_obra")
    assert por_defecto.status_code == foto.status_code == 201
    assert por_defecto.json()["categoria"] == "adjunto"
    assert foto.json()["categoria"] == "foto_obra"
    assert len(cliente.get(f"{URL}/1/archivos").json()) == 2
    solo = cliente.get(f"{URL}/1/archivos", params={"categoria": "foto_obra"}).json()
    assert [a["id"] for a in solo] == [foto.json()["id"]]
    assert cliente.get(f"{URL}/1/archivos", params={"categoria": "otra"}).status_code == 422


def test_categoria_invalida_da_422_y_no_guarda(api_con_adjuntos):
    cliente, sesion, almacen = api_con_adjuntos
    assert _subir(cliente, categoria="otra").status_code == 422
    with sesion() as db:
        assert db.scalars(select(Archivo)).all() == []
    assert list(almacen.objetos_dir.iterdir()) == []


def test_borra_archivo_y_su_objeto(api_con_adjuntos):
    cliente, sesion, almacen = api_con_adjuntos
    subido = _subir(cliente).json()
    respuesta = cliente.delete(f"{URL}/1/archivos/{subido['id']}")
    assert respuesta.status_code == 204
    assert respuesta.content == b""
    with sesion() as db:
        assert db.get(Archivo, subido["id"]) is None
    assert list(almacen.objetos_dir.iterdir()) == []
    assert cliente.get(f"{URL}/1/archivos").json() == []


def test_borrar_archivo_ajeno_o_inexistente_da_404(api_con_adjuntos):
    cliente, sesion, almacen = api_con_adjuntos
    subido = _subir(cliente).json()
    assert cliente.delete(f"{URL}/2/archivos/{subido['id']}").status_code == 404
    assert cliente.delete(f"{URL}/99/archivos/{subido['id']}").status_code == 404
    assert cliente.delete(f"{URL}/1/archivos/999").status_code == 404
    assert cliente.delete(f"{URL}/1/archivos/0").status_code == 422
    with sesion() as db:
        assert db.get(Archivo, subido["id"]) is not None
    assert len(list(almacen.objetos_dir.iterdir())) == 1


def test_borrar_con_fallo_de_storage_igual_borra_la_fila(api_con_adjuntos, monkeypatch):
    cliente, sesion, almacen = api_con_adjuntos
    subido = _subir(cliente).json()

    def fallar(_clave):
        raise OSError("storage caído")

    monkeypatch.setattr(almacen, "eliminar", fallar)
    assert cliente.delete(f"{URL}/1/archivos/{subido['id']}").status_code == 204
    with sesion() as db:
        assert db.get(Archivo, subido["id"]) is None


def test_borrar_suelta_el_procesamiento_que_lo_referencia(api_con_adjuntos):
    cliente, sesion, _ = api_con_adjuntos
    subido = _subir(cliente).json()
    with sesion.begin() as db:
        db.add(
            Procesamiento(id=1, calculo_id=1, archivo_id=subido["id"], tipo="plano", estado="listo")
        )
    assert cliente.delete(f"{URL}/1/archivos/{subido['id']}").status_code == 204
    with sesion() as db:
        proc = db.get(Procesamiento, 1)
        assert proc is not None
        assert proc.archivo_id is None
