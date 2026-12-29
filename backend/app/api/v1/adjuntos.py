from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Response, status
from sqlalchemy.orm import Session

from app.api.v1.archivos import AlmacenamientoDep, ArchivoDep
from app.api.v1.schemas.archivos import AdjuntoOut, AdjuntoSubidoOut
from app.application.adjuntos import (
    CalculoNoEncontradoError,
    NombreAdjuntoInvalidoError,
    asociar_archivo,
    eliminar_adjunto,
    listar_archivos,
    obtener_adjunto,
)
from app.core.config import settings
from app.domain.almacenamiento import (
    ArchivoDemasiadoGrandeError,
    ArchivoNoEncontradoError,
    TipoMimeNoPermitidoError,
)
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/calculos/{calculo_id}/archivos", tags=["archivos"])
Id = Annotated[int, Path(gt=0, le=2_147_483_647)]
Db = Annotated[Session, Depends(get_db)]
Categoria = Literal["adjunto", "foto_obra"]


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_adjunto(
    calculo_id: Id,
    archivo: ArchivoDep,
    almacenamiento: AlmacenamientoDep,
    db: Db,
    categoria: Annotated[Categoria, Form()] = "adjunto",
) -> AdjuntoSubidoOut:
    limite = settings.almacenamiento_max_bytes
    try:
        if archivo.size is not None and archivo.size > limite:
            raise ArchivoDemasiadoGrandeError(f"El archivo supera el máximo de {limite} bytes")
        contenido = archivo.file.read(limite + 1)
        if len(contenido) > limite:
            raise ArchivoDemasiadoGrandeError(f"El archivo supera el máximo de {limite} bytes")
        adjunto, objeto = asociar_archivo(
            db,
            almacenamiento,
            calculo_id,
            nombre_original=archivo.filename or "",
            contenido=contenido,
            mime=archivo.content_type,
            categoria=categoria,
        )
    except ArchivoDemasiadoGrandeError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    except TipoMimeNoPermitidoError as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    except CalculoNoEncontradoError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except NombreAdjuntoInvalidoError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    return AdjuntoSubidoOut(
        **AdjuntoOut.model_validate(adjunto).model_dump(),
        url_descarga_firmada=objeto.url_descarga_firmada,
        expira_en=objeto.expira_en,
    )


@router.get("")
def consultar_adjuntos(
    calculo_id: Id, db: Db, categoria: Categoria | None = None
) -> list[AdjuntoOut]:
    try:
        return [
            AdjuntoOut.model_validate(adjunto)
            for adjunto in listar_archivos(db, calculo_id, categoria)
        ]
    except CalculoNoEncontradoError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{archivo_id}/url-descarga")
def consultar_url_adjunto(
    calculo_id: Id, archivo_id: Id, almacenamiento: AlmacenamientoDep, db: Db
) -> AdjuntoSubidoOut:
    adjunto = obtener_adjunto(db, calculo_id, archivo_id)
    if adjunto is None:
        raise HTTPException(status_code=404, detail="El archivo no está asociado a este cálculo")
    try:
        url, expira_en = almacenamiento.generar_url_descarga_por_clave(adjunto.storage_key)
    except ArchivoNoEncontradoError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return AdjuntoSubidoOut(
        **AdjuntoOut.model_validate(adjunto).model_dump(),
        url_descarga_firmada=url,
        expira_en=expira_en,
    )


@router.delete("/{archivo_id}", status_code=status.HTTP_204_NO_CONTENT)
def borrar_adjunto(
    calculo_id: Id, archivo_id: Id, almacenamiento: AlmacenamientoDep, db: Db
) -> Response:
    adjunto = obtener_adjunto(db, calculo_id, archivo_id)
    if adjunto is None:
        raise HTTPException(status_code=404, detail="El archivo no está asociado a este cálculo")
    eliminar_adjunto(db, almacenamiento, adjunto)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
