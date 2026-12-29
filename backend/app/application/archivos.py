from datetime import datetime

from app.domain.almacenamiento import AlmacenamientoArchivos, ObjetoAlmacenado


def subir_archivo(
    almacenamiento: AlmacenamientoArchivos,
    *,
    nombre_original: str,
    contenido: bytes,
    mime: str | None,
) -> ObjetoAlmacenado:
    return almacenamiento.subir(
        nombre_original=nombre_original,
        contenido=contenido,
        mime=mime,
    )


def obtener_url_descarga_firmada(
    almacenamiento: AlmacenamientoArchivos, *, id: str
) -> tuple[str, datetime]:
    return almacenamiento.generar_url_descarga(id)


def descargar_archivo_firmado(
    almacenamiento: AlmacenamientoArchivos,
    *,
    id: str,
    expira: int,
    firma: str,
) -> tuple[bytes, str, str]:
    return almacenamiento.obtener_para_descarga(id=id, expira=expira, firma=firma)
