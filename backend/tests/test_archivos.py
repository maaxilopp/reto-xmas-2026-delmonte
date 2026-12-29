import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import router as api_v1_router
from app.api.v1.archivos import get_almacenamiento
from app.api.v1.dependencias import get_current_user
from app.core.config import settings
from app.infrastructure.almacenamiento import (
    AlmacenamientoBucketLocal,
    obtener_almacenamiento,
)
from tests.conftest import usuario_de_prueba


def _crear_client(tmp_path) -> TestClient:
    almacen = AlmacenamientoBucketLocal(
        ruta_base=str(tmp_path / "bucket"),
        secreto_firma="secreto-test",
        ttl_segundos=60,
        max_bytes=25 * 1024 * 1024,
        mime_permitidos=settings.almacenamiento_mime_permitidos,
    )
    app = FastAPI()
    app.include_router(api_v1_router)
    app.dependency_overrides[get_current_user] = usuario_de_prueba
    app.dependency_overrides[get_almacenamiento] = lambda: almacen
    return TestClient(app)


def test_subir_y_descargar_con_url_firmada(tmp_path):
    client = _crear_client(tmp_path)
    contenido = b"%PDF-1.4 contenido de prueba"

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": ("plano.pdf", contenido, "application/pdf")},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["nombre_original"] == "plano.pdf"
    assert data["tamano_bytes"] == len(contenido)
    assert "secreto-test" not in data["url_descarga_firmada"]

    resp_descarga = client.get(data["url_descarga_firmada"])
    assert resp_descarga.status_code == 200
    assert resp_descarga.content == contenido


def test_rechaza_mas_de_25mb_con_413(tmp_path):
    client = _crear_client(tmp_path)
    archivo_grande = b"x" * (25 * 1024 * 1024 + 1)

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": ("pesado.pdf", archivo_grande, "application/pdf")},
    )
    assert resp.status_code == 413


@pytest.mark.parametrize(
    ("nombre", "mime", "contenido"),
    [
        ("documento.pdf", "application/pdf", b"MZ ejecutable"),
        ("plano.dwg", "image/vnd.dwg", b"no-es-un-dwg"),
        ("plano.dxf", "image/vnd.dxf", b"no-es-un-dxf"),
    ],
)
def test_rechaza_archivo_cuyo_contenido_no_coincide_con_el_tipo(tmp_path, nombre, mime, contenido):
    client = _crear_client(tmp_path)

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": (nombre, contenido, mime)},
    )

    assert resp.status_code == 415
    assert "no coincide" in resp.json()["detail"]


@pytest.mark.parametrize(
    ("nombre", "mime"),
    [
        ("virus.exe", "application/x-msdownload"),
        ("virus.exe", "application/octet-stream"),
        ("a.exe", "image/png"),
    ],
)
def test_rechaza_ejecutable_incluso_con_mime_suplantado_con_415(tmp_path, nombre, mime):
    client = _crear_client(tmp_path)

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": (nombre, b"MZ...", mime)},
    )
    assert resp.status_code == 415


def test_rechaza_firma_invalida_con_401(tmp_path):
    client = _crear_client(tmp_path)
    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": ("audio.mp3", b"ID3...", "audio/mpeg")},
    )
    id = resp.json()["id"]

    resp_bad = client.get(f"/api/v1/archivos/descargar?id={id}&expira=9999999999&firma=firma-falsa")
    assert resp_bad.status_code == 401


@pytest.mark.parametrize(
    ("nombre", "mime_enviado", "mime_esperado", "contenido"),
    [
        ("estructura.dwg", "application/octet-stream", "image/vnd.dwg", b"AC1018"),
        ("pieza.dxf", "application/octet-stream", "image/vnd.dxf", b"0\nSECTION\n"),
        ("foto_obra.heic", "image/heic", "image/heic", b"contenido-valido"),
        ("nota_voz.m4a", "audio/x-m4a", "audio/x-m4a", bytes.fromhex("00000018667479704d344120")),
        ("audio_cel.aac", "audio/aac", "audio/aac", bytes.fromhex("fff150")),
    ],
)
def test_acepta_formatos_autocad_y_celular(
    tmp_path, nombre, mime_enviado, mime_esperado, contenido
):
    client = _crear_client(tmp_path)

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": (nombre, contenido, mime_enviado)},
    )
    assert resp.status_code == 201
    assert resp.json()["mime"] == mime_esperado


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("estructura.dwg", b"MZ ejecutable"),
        ("pieza.dxf", b"texto que no es un DXF"),
    ],
)
def test_rechaza_planos_con_firma_falsa_en_endpoint(tmp_path, nombre, contenido):
    client = _crear_client(tmp_path)

    resp = client.post(
        "/api/v1/archivos",
        files={"archivo": (nombre, contenido, "application/octet-stream")},
    )

    assert resp.status_code == 415
    assert "no coincide" in resp.json()["detail"]


def test_proveedor_minio_no_implementado_lanza_error(monkeypatch):
    monkeypatch.setattr(settings, "almacenamiento_proveedor", "minio")
    with pytest.raises(ValueError, match="no soportado"):
        obtener_almacenamiento()
