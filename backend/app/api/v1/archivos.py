from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from app.api.v1.schemas.archivos import ArchivoSubidoOut, UrlDescargaFirmadaOut
from app.application.archivos import (
    descargar_archivo_firmado,
    obtener_url_descarga_firmada,
    subir_archivo,
)
from app.domain.almacenamiento import (
    AlmacenamientoArchivos,
    ArchivoDemasiadoGrandeError,
    ArchivoNoEncontradoError,
    FirmaInvalidaError,
    TipoMimeNoPermitidoError,
)
from app.infrastructure.almacenamiento import obtener_almacenamiento

router = APIRouter(prefix="/archivos", tags=["archivos"])
# Sin sesión: la descarga se autoriza con la firma y el vencimiento del link.
router_publico = APIRouter(prefix="/archivos", tags=["archivos"])


def get_almacenamiento() -> AlmacenamientoArchivos:
    return obtener_almacenamiento()


AlmacenamientoDep = Annotated[AlmacenamientoArchivos, Depends(get_almacenamiento)]
ArchivoDep = Annotated[UploadFile, File(...)]


@router.post(
    "",
    response_model=ArchivoSubidoOut,
    status_code=status.HTTP_201_CREATED,
)
async def crear_archivo(
    archivo: ArchivoDep,
    almacenamiento: AlmacenamientoDep,
) -> ArchivoSubidoOut:
    contenido = await archivo.read()
    try:
        resultado = subir_archivo(
            almacenamiento,
            nombre_original=archivo.filename or "archivo",
            contenido=contenido,
            mime=archivo.content_type,
        )
    except ArchivoDemasiadoGrandeError as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc
    except TipoMimeNoPermitidoError as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)
        ) from exc

    return ArchivoSubidoOut(
        id=resultado.id,
        nombre_original=resultado.nombre_original,
        mime=resultado.mime,
        tamano_bytes=resultado.tamano_bytes,
        storage_key=resultado.storage_key,
        url_descarga_firmada=resultado.url_descarga_firmada,
        expira_en=resultado.expira_en,
    )


@router.get("/{id}/url-descarga", response_model=UrlDescargaFirmadaOut)
def obtener_url_descarga(
    id: str,
    almacenamiento: AlmacenamientoDep = ...,
) -> UrlDescargaFirmadaOut:
    try:
        url, expira_en = obtener_url_descarga_firmada(almacenamiento, id=id)
    except ArchivoNoEncontradoError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UrlDescargaFirmadaOut(
        id=id,
        url_descarga_firmada=url,
        expira_en=expira_en,
    )


@router_publico.get("/descargar")
def descargar_archivo(
    id: str = Query(..., min_length=1),
    expira: int = Query(...),
    firma: str = Query(..., min_length=1),
    almacenamiento: AlmacenamientoDep = ...,
) -> Response:
    try:
        contenido, mime, nombre_original = descargar_archivo_firmado(
            almacenamiento,
            id=id,
            expira=expira,
            firma=firma,
        )
    except FirmaInvalidaError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except ArchivoNoEncontradoError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return Response(
        content=contenido,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{nombre_original}"'},
    )
