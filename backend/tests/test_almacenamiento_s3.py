"""Adaptador S3 (#76). Nunca contra el S3 real: Stubber de botocore o un cliente falso."""

import io
from datetime import date
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import ANY, Stubber
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import router as api_v1_router
from app.api.v1.archivos import get_almacenamiento
from app.api.v1.dependencias import get_current_user
from app.core.config import settings
from app.domain.almacenamiento import (
    ArchivoDemasiadoGrandeError,
    ArchivoNoEncontradoError,
    FirmaInvalidaError,
    TipoMimeNoPermitidoError,
)
from app.infrastructure.almacenamiento import AlmacenamientoS3, obtener_almacenamiento
from app.infrastructure.db.models import Archivo, Calculo, Usuario
from app.infrastructure.db.session import get_db
from app.main import app
from tests.conftest import usuario_de_prueba

BUCKET = "bucket-de-prueba"
PDF = b"%PDF-1.4 plano de prueba"


class S3Falso:
    """Cliente S3 en memoria con las cuatro operaciones que usa el adaptador."""

    def __init__(self) -> None:
        self.objetos: dict[tuple[str, str], dict] = {}

    def put_object(self, *, Bucket, Key, Body, ContentType, Metadata):  # noqa: N803
        self.objetos[(Bucket, Key)] = {
            "Body": Body,
            "ContentType": ContentType,
            "Metadata": Metadata,
        }

    def list_objects_v2(self, *, Bucket, Prefix, MaxKeys):  # noqa: N803
        claves = sorted(k for b, k in self.objetos if b == Bucket and k.startswith(Prefix))
        return {"Contents": [{"Key": k} for k in claves[:MaxKeys]]} if claves else {}

    def get_object(self, *, Bucket, Key):  # noqa: N803
        if (Bucket, Key) not in self.objetos:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        obj = self.objetos[(Bucket, Key)]
        return {**obj, "Body": io.BytesIO(obj["Body"])}

    def delete_object(self, *, Bucket, Key):  # noqa: N803
        self.objetos.pop((Bucket, Key), None)


def _almacen(cliente) -> AlmacenamientoS3:
    return AlmacenamientoS3(
        cliente=cliente,
        bucket=BUCKET,
        secreto_firma="secreto-test",
        ttl_segundos=60,
        max_bytes=1024,
        mime_permitidos=settings.almacenamiento_mime_permitidos,
    )


def _cliente_real():
    # Cliente de boto3 sin red: el Stubber responde en lugar del servidor.
    return boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url="http://s3.invalido:9000",
        aws_access_key_id="x",
        aws_secret_access_key="x",
    )


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


# --- Lo que se le pide a S3 (Stubber) ---------------------------------------------------


def test_subir_guarda_el_objeto_con_su_clave_mime_y_nombre():
    cliente = _cliente_real()
    with Stubber(cliente) as stub:
        stub.add_response(
            "put_object",
            {},
            {
                "Bucket": BUCKET,
                "Key": ANY,
                "Body": PDF,
                "ContentType": "application/pdf",
                "Metadata": {"nombre-original": "plano_final.pdf"},
            },
        )
        objeto = _almacen(cliente).subir(
            nombre_original="plano final.pdf", contenido=PDF, mime="application/pdf"
        )
        stub.assert_no_pending_responses()

    assert objeto.storage_key == f"bucket/{objeto.id}/plano_final.pdf"
    assert objeto.tamano_bytes == len(PDF)
    # La URL firmada lleva la clave: descargar no tiene que buscarla en el bucket.
    assert _query(objeto.url_descarga_firmada)["id"] == objeto.storage_key


def test_descargar_lee_el_objeto_por_su_clave_sin_listar():
    cliente = _cliente_real()
    almacen = _almacen(cliente)
    archivo_id = "a" * 32
    clave = f"bucket/{archivo_id}/plano.pdf"
    with Stubber(cliente) as stub:
        stub.add_response(
            "get_object",
            {
                "Body": io.BytesIO(PDF),
                "ContentType": "application/pdf",
                "Metadata": {"nombre-original": "plano.pdf"},
            },
            {"Bucket": BUCKET, "Key": clave},
        )
        url, _ = almacen.generar_url_descarga_por_clave(clave)
        q = _query(url)
        resultado = almacen.obtener_para_descarga(
            id=q["id"], expira=int(q["expira"]), firma=q["firma"]
        )
        stub.assert_no_pending_responses()

    assert resultado == (PDF, "application/pdf", "plano.pdf")


def test_objeto_que_ya_no_esta_en_el_bucket_es_404():
    cliente = _cliente_real()
    almacen = _almacen(cliente)
    clave = f"bucket/{'b' * 32}/plano.pdf"
    with Stubber(cliente) as stub:
        stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
        url, _ = almacen.generar_url_descarga_por_clave(clave)
        q = _query(url)
        with pytest.raises(ArchivoNoEncontradoError):
            almacen.obtener_para_descarga(id=q["id"], expira=int(q["expira"]), firma=q["firma"])


def test_otro_error_de_s3_no_se_disfraza_de_404():
    cliente = _cliente_real()
    almacen = _almacen(cliente)
    clave = f"bucket/{'c' * 32}/x"
    with Stubber(cliente) as stub:
        stub.add_client_error("get_object", service_error_code="AccessDenied", http_status_code=403)
        url, _ = almacen.generar_url_descarga_por_clave(clave)
        q = _query(url)
        with pytest.raises(ClientError):
            almacen.obtener_para_descarga(id=q["id"], expira=int(q["expira"]), firma=q["firma"])


def test_url_por_clave_y_eliminar_usan_la_clave_sin_listar():
    cliente = _cliente_real()
    almacen = _almacen(cliente)
    clave = f"bucket/{'d' * 32}/plano.pdf"
    with Stubber(cliente) as stub:  # solo se espera el borrado: un listado haría fallar el test
        stub.add_response("delete_object", {}, {"Bucket": BUCKET, "Key": clave})
        url, _ = almacen.generar_url_descarga_por_clave(clave)
        almacen.eliminar(clave)
        stub.assert_no_pending_responses()
    assert _query(url)["id"] == clave


def test_validaciones_de_tamano_y_mime_no_llegan_a_s3():
    cliente = _cliente_real()
    almacen = _almacen(cliente)
    with Stubber(cliente):  # sin respuestas: cualquier llamada a S3 haría fallar el test
        with pytest.raises(ArchivoDemasiadoGrandeError):
            almacen.subir(
                nombre_original="grande.pdf", contenido=b"x" * 1025, mime="application/pdf"
            )
        with pytest.raises(TipoMimeNoPermitidoError):
            almacen.subir(nombre_original="virus.exe", contenido=b"MZ", mime="application/pdf")


# --- Comportamiento con un cliente falso ------------------------------------------------


def test_firma_invalida_o_vencida_no_toca_s3():
    almacen = _almacen(S3Falso())
    objeto = almacen.subir(nombre_original="p.pdf", contenido=PDF, mime="application/pdf")
    q = _query(objeto.url_descarga_firmada)
    with pytest.raises(FirmaInvalidaError):
        almacen.obtener_para_descarga(id=q["id"], expira=int(q["expira"]), firma="0" * 64)
    with pytest.raises(FirmaInvalidaError, match="expirado"):
        almacen.obtener_para_descarga(id=q["id"], expira=1, firma=q["firma"])
    # La firma cubre la clave: no sirve para descargar otro objeto.
    otra = f"bucket/{'e' * 32}/p.pdf"
    with pytest.raises(FirmaInvalidaError):
        almacen.obtener_para_descarga(id=otra, expira=int(q["expira"]), firma=q["firma"])


def test_id_inexistente_o_mal_formado_es_404():
    almacen = _almacen(S3Falso())
    with pytest.raises(ArchivoNoEncontradoError):
        almacen.generar_url_descarga("f" * 32)
    with pytest.raises(ArchivoNoEncontradoError):
        almacen.generar_url_descarga("../otro")
    with pytest.raises(ArchivoNoEncontradoError):
        almacen.generar_url_descarga_por_clave("sin/formato")
    # Una clave mal formada no llega a S3 aunque venga firmada.
    url, _ = almacen._url.generar("../otro")
    q = _query(url)
    with pytest.raises(ArchivoNoEncontradoError):
        almacen.obtener_para_descarga(id=q["id"], expira=int(q["expira"]), firma=q["firma"])


def test_url_por_clave_y_eliminar():
    s3 = S3Falso()
    almacen = _almacen(s3)
    objeto = almacen.subir(nombre_original="foto.png", contenido=b"\x89PNG", mime="image/png")
    url, _ = almacen.generar_url_descarga_por_clave(objeto.storage_key)
    assert _query(url)["id"] == objeto.storage_key
    # Con solo el id (POST /archivos) se busca la clave en el bucket.
    url_por_id, _ = almacen.generar_url_descarga(objeto.id)
    assert _query(url_por_id)["id"] == objeto.storage_key

    almacen.eliminar(objeto.storage_key)
    assert s3.objetos == {}
    almacen.eliminar(objeto.storage_key)  # borrar dos veces no falla


def test_api_sube_al_bucket_y_la_descarga_firmada_devuelve_lo_mismo():
    s3 = S3Falso()
    almacen = _almacen(s3)
    app = FastAPI()
    app.include_router(api_v1_router)
    app.dependency_overrides[get_current_user] = usuario_de_prueba
    app.dependency_overrides[get_almacenamiento] = lambda: almacen
    client = TestClient(app)

    resp = client.post("/api/v1/archivos", files={"archivo": ("plano.pdf", PDF, "application/pdf")})
    assert resp.status_code == 201
    data = resp.json()
    assert list(s3.objetos) == [(BUCKET, data["storage_key"])]

    descarga = client.get(data["url_descarga_firmada"])
    assert descarga.status_code == 200
    assert descarga.content == PDF
    assert descarga.headers["content-type"] == "application/pdf"
    assert 'filename="plano.pdf"' in descarga.headers["content-disposition"]


# --- Elección del proveedor -------------------------------------------------------------


def test_proveedor_s3_usa_el_bucket_de_settings_y_path_style(monkeypatch):
    monkeypatch.setattr(settings, "almacenamiento_proveedor", "s3")
    monkeypatch.setattr(settings, "s3_bucket", "bucket-del-reto")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "x")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "http://s3.invalido:9000")

    almacen = obtener_almacenamiento()

    assert isinstance(almacen, AlmacenamientoS3)
    assert almacen.bucket == "bucket-del-reto"
    assert almacen._s3.meta.config.s3["addressing_style"] == "path"
    assert almacen._s3.meta.endpoint_url == "http://s3.invalido:9000"


# --- Adjuntos de un cálculo guardados en S3 (criterio de #76) ---------------------------


@pytest.fixture
def api_adjuntos_s3(monkeypatch):
    motor = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for modelo in (Usuario, Calculo, Archivo):
        modelo.__table__.create(motor)
    sesion = sessionmaker(motor, expire_on_commit=False)
    with sesion.begin() as db:
        db.add(Usuario(id=1, nombre="Usuario", cedula="12345672", password_hash="test"))
        db.flush()
        db.add(Calculo(id=1, usuario_id=1, nombre="Obra", fecha=date(2026, 12, 14)))

    s3 = S3Falso()
    almacen = _almacen(s3)

    def obtener_sesion():
        with sesion() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, obtener_sesion)
    monkeypatch.setitem(app.dependency_overrides, get_almacenamiento, lambda: almacen)
    try:
        with TestClient(app, raise_server_exceptions=False) as cliente:
            yield cliente, sesion, s3
    finally:
        motor.dispose()


def test_adjunto_se_guarda_en_el_bucket_y_se_descarga_igual(api_adjuntos_s3):
    cliente, sesion, s3 = api_adjuntos_s3
    respuesta = cliente.post(
        "/api/v1/calculos/1/archivos", files={"archivo": ("plano.pdf", PDF, "application/pdf")}
    )
    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()

    with sesion() as db:
        storage_key = db.get(Archivo, datos["id"]).storage_key
    assert list(s3.objetos) == [(BUCKET, storage_key)]

    url = cliente.get(f"/api/v1/calculos/1/archivos/{datos['id']}/url-descarga")
    assert url.status_code == 200
    descarga = cliente.get(url.json()["url_descarga_firmada"])
    assert descarga.status_code == 200
    assert descarga.content == PDF


def test_si_falla_la_base_el_adjunto_se_borra_del_bucket(api_adjuntos_s3, monkeypatch):
    cliente, _, s3 = api_adjuntos_s3

    def fallar_commit(_db):
        raise RuntimeError("fallo simulado al guardar")

    monkeypatch.setattr(Session, "commit", fallar_commit)
    respuesta = cliente.post(
        "/api/v1/calculos/1/archivos", files={"archivo": ("plano.pdf", PDF, "application/pdf")}
    )
    assert respuesta.status_code == 500
    assert s3.objetos == {}
