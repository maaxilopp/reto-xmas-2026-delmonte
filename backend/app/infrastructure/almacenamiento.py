import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings
from app.domain.almacenamiento import (
    AlmacenamientoArchivos,
    ArchivoNoEncontradoError,
    FirmaInvalidaError,
    ObjetoAlmacenado,
    validar_archivo,
)

_NOMBRE_SEGURO_RE = re.compile(r"[^A-Za-z0-9._-]")
_ID_LOCAL_RE = re.compile(r"[0-9a-f]{32}")
logger = logging.getLogger(__name__)


def _sanitizar_nombre(nombre: str) -> str:
    base = Path(nombre or "archivo").name
    limpio = _NOMBRE_SEGURO_RE.sub("_", base).strip("._")
    # nombre_original es VARCHAR(255) en la base: se conserva el final (la extensión).
    return limpio[-255:] or "archivo"


def _nueva_clave(nombre_limpio: str) -> tuple[str, str]:
    """Id del archivo y su storage_key. La clave admite 255 caracteres con "bucket/" y el UUID."""
    archivo_id = uuid4().hex
    return archivo_id, f"bucket/{archivo_id}/{nombre_limpio[:215]}"


class _UrlFirmada:
    """URL de descarga propia (/archivos/descargar), firmada con HMAC y con vencimiento.

    La comparten todos los adaptadores: la descarga siempre pasa por el backend.
    """

    def __init__(self, secreto_firma: str | None, ttl_segundos: int | None) -> None:
        secreto_valor = (
            secreto_firma if secreto_firma is not None else settings.almacenamiento_firma_secreto
        )
        if not secreto_valor or not secreto_valor.strip():
            raise ValueError("ALMACENAMIENTO_FIRMA_SECRETO es obligatorio y no puede estar vacío")
        self._secreto = secreto_valor.encode("utf-8")
        self.ttl_segundos = (
            ttl_segundos if ttl_segundos is not None else settings.almacenamiento_url_ttl_segundos
        )

    def _firmar(self, archivo_id: str, expira_ts: int) -> str:
        mensaje = f"{archivo_id}:{expira_ts}".encode()
        return hmac.new(self._secreto, mensaje, hashlib.sha256).hexdigest()

    def generar(self, archivo_id: str) -> tuple[str, datetime]:
        expira_en = datetime.now(UTC) + timedelta(seconds=self.ttl_segundos)
        expira_ts = int(expira_en.timestamp())
        firma = self._firmar(archivo_id, expira_ts)
        query = urlencode({"id": archivo_id, "expira": expira_ts, "firma": firma})
        return f"/api/v1/archivos/descargar?{query}", expira_en

    def verificar(self, archivo_id: str, expira: int, firma: str) -> None:
        if expira < int(datetime.now(UTC).timestamp()):
            raise FirmaInvalidaError("La URL firmada ha expirado")
        if not hmac.compare_digest(firma, self._firmar(archivo_id, expira)):
            raise FirmaInvalidaError("Firma de descarga inválida")


def _id_desde_clave(storage_key: str) -> str:
    partes = storage_key.split("/", 2)
    if len(partes) != 3 or partes[0] != "bucket" or not _ID_LOCAL_RE.fullmatch(partes[1]):
        raise ArchivoNoEncontradoError("La clave del archivo no es válida")
    return partes[1]


class AlmacenamientoBucketLocal:
    """Adaptador de bucket desacoplado configurado por variables de entorno."""

    def __init__(
        self,
        *,
        ruta_base: str | None = None,
        secreto_firma: str | None = None,
        ttl_segundos: int | None = None,
        max_bytes: int | None = None,
        mime_permitidos: list[str] | None = None,
    ) -> None:
        self._url = _UrlFirmada(secreto_firma, ttl_segundos)

        self.base_dir = Path(ruta_base or settings.almacenamiento_ruta_base).resolve()
        self.objetos_dir = self.base_dir / "objetos"
        self.meta_dir = self.base_dir / "meta"
        self.objetos_dir.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)

        self.max_bytes = max_bytes if max_bytes is not None else settings.almacenamiento_max_bytes
        self.mime_permitidos = (
            mime_permitidos
            if mime_permitidos is not None
            else settings.almacenamiento_mime_permitidos
        )

    def _ruta_objeto(self, archivo_id: str) -> Path:
        return self.objetos_dir / archivo_id

    def _ruta_meta(self, archivo_id: str) -> Path:
        return self.meta_dir / f"{archivo_id}.json"

    def _leer_meta(self, archivo_id: str) -> dict[str, object]:
        if not _ID_LOCAL_RE.fullmatch(archivo_id):
            raise ArchivoNoEncontradoError(f"No existe el archivo '{archivo_id}'")
        meta_path = self._ruta_meta(archivo_id)
        obj_path = self._ruta_objeto(archivo_id)
        if not meta_path.exists() or not obj_path.exists():
            raise ArchivoNoEncontradoError(f"No existe el archivo '{archivo_id}'")
        return json.loads(meta_path.read_text(encoding="utf-8"))

    def subir(
        self,
        *,
        nombre_original: str,
        contenido: bytes,
        mime: str | None,
    ) -> ObjetoAlmacenado:
        mime_limpio, tamano = validar_archivo(
            nombre_original=nombre_original,
            contenido=contenido,
            mime=mime,
            max_bytes=self.max_bytes,
            mime_permitidos=self.mime_permitidos,
        )

        nombre_limpio = _sanitizar_nombre(nombre_original)
        archivo_id, storage_key = _nueva_clave(nombre_limpio)
        meta = {
            "id": archivo_id,
            "nombre_original": nombre_limpio,
            "mime": mime_limpio,
            "tamano_bytes": tamano,
            "storage_key": storage_key,
        }
        try:
            self._ruta_objeto(archivo_id).write_bytes(contenido)
            self._ruta_meta(archivo_id).write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8"
            )
            url_firmada, expira_en = self.generar_url_descarga(archivo_id)
        except (OSError, ArchivoNoEncontradoError):
            try:
                self.eliminar(storage_key)
            except OSError:
                logger.exception("No se pudo limpiar la carga física incompleta")
            raise
        return ObjetoAlmacenado(
            id=archivo_id,
            nombre_original=nombre_limpio,
            mime=mime_limpio,
            tamano_bytes=tamano,
            storage_key=storage_key,
            url_descarga_firmada=url_firmada,
            expira_en=expira_en,
        )

    def generar_url_descarga(self, archivo_id: str) -> tuple[str, datetime]:
        self._leer_meta(archivo_id)
        return self._url.generar(archivo_id)

    def generar_url_descarga_por_clave(self, storage_key: str) -> tuple[str, datetime]:
        return self.generar_url_descarga(_id_desde_clave(storage_key))

    def eliminar(self, storage_key: str) -> None:
        try:
            archivo_id = _id_desde_clave(storage_key)
        except ArchivoNoEncontradoError:
            return
        self._ruta_objeto(archivo_id).unlink(missing_ok=True)
        self._ruta_meta(archivo_id).unlink(missing_ok=True)

    def obtener_para_descarga(self, *, id: str, expira: int, firma: str) -> tuple[bytes, str, str]:
        self._url.verificar(id, expira, firma)
        meta = self._leer_meta(id)
        contenido = self._ruta_objeto(id).read_bytes()
        return (
            contenido,
            str(meta["mime"]),
            str(meta["nombre_original"]),
        )


class AlmacenamientoS3:
    """Adaptador para el bucket S3 del reto (RustFS en el cluster).

    El objeto se guarda con su `storage_key` como clave y el MIME y el nombre en sus metadatos.
    La descarga no usa URLs prefirmadas de S3 (el endpoint del cluster es interno): pasa por
    nuestra URL firmada y el backend lee el objeto. Esa URL lleva la `storage_key` en `id`
    (la firma la cubre), así descargar no tiene que buscar la clave en el bucket.
    Credenciales, endpoint y región los toma boto3 del entorno (AWS_*); el bucket sale de
    `settings.s3_bucket`.
    """

    _META_NOMBRE = "nombre-original"

    def __init__(
        self,
        *,
        cliente: Any | None = None,
        bucket: str | None = None,
        secreto_firma: str | None = None,
        ttl_segundos: int | None = None,
        max_bytes: int | None = None,
        mime_permitidos: list[str] | None = None,
    ) -> None:
        self._url = _UrlFirmada(secreto_firma, ttl_segundos)
        self.bucket = bucket or settings.s3_bucket
        if cliente is None:
            estilo = "path" if settings.s3_force_path_style else "auto"
            cliente = boto3.client("s3", config=Config(s3={"addressing_style": estilo}))
        self._s3 = cliente
        self.max_bytes = max_bytes if max_bytes is not None else settings.almacenamiento_max_bytes
        self.mime_permitidos = (
            mime_permitidos
            if mime_permitidos is not None
            else settings.almacenamiento_mime_permitidos
        )

    def _buscar_clave(self, archivo_id: str) -> str:
        """Busca la clave por el prefijo `bucket/<id>/`: solo cuando no se tiene la storage_key."""
        if not _ID_LOCAL_RE.fullmatch(archivo_id):
            raise ArchivoNoEncontradoError(f"No existe el archivo '{archivo_id}'")
        respuesta = self._s3.list_objects_v2(
            Bucket=self.bucket, Prefix=f"bucket/{archivo_id}/", MaxKeys=1
        )
        objetos = respuesta.get("Contents") or []
        if not objetos:
            raise ArchivoNoEncontradoError(f"No existe el archivo '{archivo_id}'")
        return objetos[0]["Key"]

    def subir(
        self,
        *,
        nombre_original: str,
        contenido: bytes,
        mime: str | None,
    ) -> ObjetoAlmacenado:
        mime_limpio, tamano = validar_archivo(
            nombre_original=nombre_original,
            contenido=contenido,
            mime=mime,
            max_bytes=self.max_bytes,
            mime_permitidos=self.mime_permitidos,
        )
        # El nombre sanitizado es ASCII: entra en los metadatos de S3 sin codificar.
        nombre_limpio = _sanitizar_nombre(nombre_original)
        archivo_id, storage_key = _nueva_clave(nombre_limpio)
        self._s3.put_object(
            Bucket=self.bucket,
            Key=storage_key,
            Body=contenido,
            ContentType=mime_limpio,
            Metadata={self._META_NOMBRE: nombre_limpio},
        )
        url_firmada, expira_en = self._url.generar(storage_key)
        return ObjetoAlmacenado(
            id=archivo_id,
            nombre_original=nombre_limpio,
            mime=mime_limpio,
            tamano_bytes=tamano,
            storage_key=storage_key,
            url_descarga_firmada=url_firmada,
            expira_en=expira_en,
        )

    def generar_url_descarga(self, archivo_id: str) -> tuple[str, datetime]:
        # Solo llega el id (POST /archivos no guarda fila en Archivo): hay que buscar la clave.
        return self.generar_url_descarga_por_clave(self._buscar_clave(archivo_id))

    def generar_url_descarga_por_clave(self, storage_key: str) -> tuple[str, datetime]:
        _id_desde_clave(storage_key)
        return self._url.generar(storage_key)

    def eliminar(self, storage_key: str) -> None:
        try:
            _id_desde_clave(storage_key)
        except ArchivoNoEncontradoError:
            return
        self._s3.delete_object(Bucket=self.bucket, Key=storage_key)

    def obtener_para_descarga(self, *, id: str, expira: int, firma: str) -> tuple[bytes, str, str]:
        """`id` es la storage_key que puso la URL firmada."""
        self._url.verificar(id, expira, firma)
        _id_desde_clave(id)
        clave = id
        try:
            respuesta = self._s3.get_object(Bucket=self.bucket, Key=clave)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                raise ArchivoNoEncontradoError(f"No existe el archivo '{id}'") from exc
            raise
        nombre = respuesta.get("Metadata", {}).get(self._META_NOMBRE) or clave.rsplit("/", 1)[-1]
        return respuesta["Body"].read(), respuesta["ContentType"], nombre


def obtener_almacenamiento() -> AlmacenamientoArchivos:
    """Devuelve el adaptador configurado por entorno (ALMACENAMIENTO_PROVEEDOR)."""
    proveedor = settings.almacenamiento_proveedor.strip().lower()
    if proveedor in {"bucket_local", "local"}:
        return AlmacenamientoBucketLocal()
    if proveedor == "s3":
        return AlmacenamientoS3()
    raise ValueError(f"Proveedor de almacenamiento no soportado: '{proveedor}'")
