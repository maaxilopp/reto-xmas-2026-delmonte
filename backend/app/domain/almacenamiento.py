import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

_EXTENSION_AUTOCAD_MIME: dict[str, str] = {
    ".dwg": "image/vnd.dwg",
    ".dxf": "image/vnd.dxf",
}

_EXTENSION_FOTO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".heic": "image/heic",
}
_MARCAS_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs"}

_EXTENSIONES_PROHIBIDAS: set[str] = {
    ".exe",
    ".msi",
    ".bat",
    ".cmd",
    ".com",
    ".scr",
    ".ps1",
    ".vbs",
    ".js",
    ".sh",
    ".dll",
    ".so",
}

_MIMES_DWG = frozenset(
    {
        "image/vnd.dwg",
        "application/acad",
        "application/x-acad",
        "application/autocad_dwg",
        "application/dwg",
        "application/x-dwg",
    }
)
_MIMES_DXF = frozenset({"image/vnd.dxf", "application/dxf", "application/x-dxf"})
_FIRMA_DXF = re.compile(rb"^\s*0\s*\r?\n\s*SECTION(?:\s|\r?\n|$)")


def _contenido_coincide_con_mime(contenido: bytes, mime: str) -> bool | None:
    """Devuelve si los bytes coinciden con una firma conocida; None si no aplica."""
    if mime == "application/pdf":
        return contenido.startswith(b"%PDF-")
    if mime in _MIMES_DWG:
        return contenido.startswith(b"AC10")
    if mime in _MIMES_DXF:
        return _FIRMA_DXF.match(contenido) is not None
    return None


def _validar_firma_contenido(contenido: bytes, mime: str) -> None:
    coincide = _contenido_coincide_con_mime(contenido, mime)
    if coincide is False:
        raise TipoMimeNoPermitidoError(f"El contenido no coincide con el tipo declarado: '{mime}'")


class ErrorAlmacenamiento(Exception):
    """Error base de almacenamiento."""


class ArchivoDemasiadoGrandeError(ErrorAlmacenamiento):
    """Supera el tamaño máximo permitido (HTTP 413)."""


class TipoMimeNoPermitidoError(ErrorAlmacenamiento):
    """Tipo MIME o extensión no permitida (HTTP 415)."""


class ArchivoNoEncontradoError(ErrorAlmacenamiento):
    """El archivo solicitado no existe (HTTP 404)."""


class FirmaInvalidaError(ErrorAlmacenamiento):
    """La URL firmada es inválida o expiró (HTTP 401)."""


@dataclass(frozen=True)
class ObjetoAlmacenado:
    id: str
    nombre_original: str
    mime: str
    tamano_bytes: int
    storage_key: str
    url_descarga_firmada: str
    expira_en: datetime


def validar_archivo(
    *,
    nombre_original: str = "",
    contenido: bytes,
    mime: str | None,
    max_bytes: int,
    mime_permitidos: list[str] | set[str] | tuple[str, ...],
) -> tuple[str, int]:
    tamano = len(contenido)
    if tamano > max_bytes:
        raise ArchivoDemasiadoGrandeError(
            f"El archivo ({tamano} bytes) supera el máximo permitido de {max_bytes} bytes"
        )

    extension = Path(nombre_original).suffix.lower()
    if extension in _EXTENSIONES_PROHIBIDAS:
        raise TipoMimeNoPermitidoError(f"Extensión de archivo no permitida: '{extension}'")

    mime_limpio = (mime or "").split(";")[0].strip().lower()
    if (not mime_limpio or mime_limpio == "application/octet-stream") and (
        extension in _EXTENSION_AUTOCAD_MIME
    ):
        mime_limpio = _EXTENSION_AUTOCAD_MIME[extension]

    permitidos_normalizados = {m.strip().lower() for m in mime_permitidos}
    if not mime_limpio or mime_limpio not in permitidos_normalizados:
        raise TipoMimeNoPermitidoError(f"Tipo MIME no permitido: '{mime_limpio or 'desconocido'}'")

    _validar_firma_contenido(contenido, mime_limpio)

    return mime_limpio, tamano


def validar_foto_adjunto(nombre: str, contenido: bytes, mime: str | None) -> str:
    """Comprueba que los formatos de foto requeridos coincidan con sus bytes."""
    mime = (mime or "").split(";")[0].strip().lower()
    mime_extension = _EXTENSION_FOTO_MIME.get(Path(nombre).suffix.lower())
    if mime in {"", "application/octet-stream"} and mime_extension:
        mime = mime_extension
    if mime_extension and mime != mime_extension:
        raise TipoMimeNoPermitidoError("El tipo declarado no coincide con la extensión de la foto")

    if mime == "image/jpeg":
        valido = contenido.startswith(b"\xff\xd8\xff")
    elif mime == "image/png":
        valido = contenido.startswith(b"\x89PNG\r\n\x1a\n")
    elif mime == "image/heic":
        fin = min(int.from_bytes(contenido[:4], "big"), len(contenido))
        marcas = (contenido[posicion : posicion + 4] for posicion in range(16, fin - 3, 4))
        valido = (
            contenido[4:8] == b"ftyp"
            and fin >= 16
            and (contenido[8:12] in _MARCAS_HEIC or any(marca in _MARCAS_HEIC for marca in marcas))
        )
    else:
        return mime
    if not valido:
        raise TipoMimeNoPermitidoError("El contenido no coincide con el formato de la foto")
    return mime


class AlmacenamientoArchivos(Protocol):
    def subir(
        self,
        *,
        nombre_original: str,
        contenido: bytes,
        mime: str | None,
    ) -> ObjetoAlmacenado: ...

    def generar_url_descarga(self, id: str) -> tuple[str, datetime]: ...

    def generar_url_descarga_por_clave(self, storage_key: str) -> tuple[str, datetime]: ...

    def eliminar(self, storage_key: str) -> None: ...

    def obtener_para_descarga(
        self, *, id: str, expira: int, firma: str
    ) -> tuple[bytes, str, str]: ...
