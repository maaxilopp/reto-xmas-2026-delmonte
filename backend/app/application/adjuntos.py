import logging
from pathlib import PureWindowsPath

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.application.archivos import subir_archivo
from app.domain.almacenamiento import AlmacenamientoArchivos, ObjetoAlmacenado, validar_foto_adjunto
from app.infrastructure.db.models import Archivo, Calculo, Procesamiento

logger = logging.getLogger(__name__)


class CalculoNoEncontradoError(Exception):
    """El cálculo al que se quiere acceder no existe."""


class NombreAdjuntoInvalidoError(ValueError):
    """El nombre no es válido para guardar el adjunto."""


def _tipo_archivo(nombre: str, mime: str) -> str:
    if PureWindowsPath(nombre).suffix.lower() in {".dwg", ".dxf"}:
        return "plano"
    if mime.startswith("image/"):
        return "foto"
    if mime.startswith("audio/"):
        return "audio"
    return "otro"


def asociar_archivo(
    db: Session,
    almacenamiento: AlmacenamientoArchivos,
    calculo_id: int,
    *,
    nombre_original: str,
    contenido: bytes,
    mime: str | None,
    categoria: str = "adjunto",
) -> tuple[Archivo, ObjetoAlmacenado]:
    nombre = PureWindowsPath(nombre_original).name.strip()
    if not nombre or len(nombre) > 255 or "\x00" in nombre:
        raise NombreAdjuntoInvalidoError(
            "El nombre del archivo debe tener entre 1 y 255 caracteres"
        )
    if db.get(Calculo, calculo_id, with_for_update={"read": True, "key_share": True}) is None:
        raise CalculoNoEncontradoError("El cálculo no existe")

    mime = validar_foto_adjunto(nombre, contenido, mime)
    objeto = subir_archivo(almacenamiento, nombre_original=nombre, contenido=contenido, mime=mime)
    try:
        adjunto = Archivo(
            calculo_id=calculo_id,
            tipo=_tipo_archivo(nombre, objeto.mime),
            categoria=categoria,
            storage_key=objeto.storage_key,
            nombre_original=nombre,
            mime=objeto.mime,
            tamano_bytes=objeto.tamano_bytes,
        )
        db.add(adjunto)
        db.commit()
    except Exception:
        db.rollback()
        try:
            almacenamiento.eliminar(objeto.storage_key)
        except OSError:
            logger.exception("No se pudo limpiar el archivo tras fallar su asociación")
        raise
    return adjunto, objeto


def listar_archivos(db: Session, calculo_id: int, categoria: str | None = None) -> list[Archivo]:
    if db.get(Calculo, calculo_id) is None:
        raise CalculoNoEncontradoError("El cálculo no existe")
    consulta = select(Archivo).where(Archivo.calculo_id == calculo_id).order_by(Archivo.id)
    if categoria is not None:
        consulta = consulta.where(Archivo.categoria == categoria)
    return list(db.scalars(consulta))


def obtener_adjunto(db: Session, calculo_id: int, archivo_id: int) -> Archivo | None:
    consulta = select(Archivo).where(Archivo.id == archivo_id, Archivo.calculo_id == calculo_id)
    return db.scalar(consulta)


def eliminar_adjunto(db: Session, almacenamiento: AlmacenamientoArchivos, adjunto: Archivo) -> None:
    """Borra la fila (y suelta los procesamientos que la referencian) y después el objeto.

    Primero la base: si falla el borrado del objeto queda un huérfano en el bucket (se loguea),
    nunca una fila que apunta a un objeto inexistente.
    """
    storage_key = adjunto.storage_key
    db.execute(
        update(Procesamiento).where(Procesamiento.archivo_id == adjunto.id).values(archivo_id=None)
    )
    db.delete(adjunto)
    db.commit()
    try:
        almacenamiento.eliminar(storage_key)
    except Exception:
        logger.exception("Se borró el archivo de la base pero no su objeto %s", storage_key)
