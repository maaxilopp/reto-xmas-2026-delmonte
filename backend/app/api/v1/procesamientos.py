from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.errores import errores_http
from app.api.v1.schemas.procesamientos import (
    ConfirmacionOut,
    ConfirmarHorasIn,
    ProcesamientoCrearIn,
    ProcesamientoEditarIn,
    ProcesamientoOut,
    RegistroHorasOut,
)
from app.application.procesamientos import (
    CalculoCerradoError,
    CalculoNoEncontradoError,
    EstadoProcesamientoInvalidoError,
    ItemNoEncontradoError,
    ItemNoPerteneceAlCalculoError,
    ProcesamientoNoEncontradoError,
    RepositorioProcesamientos,
    RolNoEncontradoError,
    TareaNoEncontradaError,
    borrar_procesamiento,
    confirmar_procesamiento,
    crear_procesamiento_texto,
    editar_procesamiento_texto,
    listar_procesamientos_de_calculo,
    obtener_procesamiento,
)
from app.infrastructure.db.repositorios.procesamientos import RepositorioProcesamientosSQL
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/procesamientos", tags=["procesamientos"])

Db = Annotated[Session, Depends(get_db)]


def get_repositorio(db: Db) -> RepositorioProcesamientos:
    return RepositorioProcesamientosSQL(db)


RepositorioDep = Annotated[RepositorioProcesamientos, Depends(get_repositorio)]


@router.post("", response_model=ProcesamientoOut, status_code=status.HTTP_201_CREATED)
def crear_procesamiento(datos: ProcesamientoCrearIn, repo: RepositorioDep) -> ProcesamientoOut:
    try:
        procesamiento = crear_procesamiento_texto(
            repo, calculo_id=datos.calculo_id, texto=datos.texto
        )
    except CalculoNoEncontradoError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CalculoCerradoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return ProcesamientoOut.model_validate(procesamiento)


@router.get("", response_model=list[ProcesamientoOut])
def listar_por_calculo(
    calculo_id: Annotated[int, Query(gt=0, le=2_147_483_647)], repo: RepositorioDep
) -> list[ProcesamientoOut]:
    try:
        procesamientos = listar_procesamientos_de_calculo(repo, calculo_id)
    except CalculoNoEncontradoError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [ProcesamientoOut.model_validate(p) for p in procesamientos]


@router.get("/{id}", response_model=ProcesamientoOut)
def obtener(
    id: Annotated[int, Path(gt=0, le=2_147_483_647)], repo: RepositorioDep
) -> ProcesamientoOut:
    procesamiento = obtener_procesamiento(repo, id)
    if procesamiento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="El procesamiento no existe"
        )
    return ProcesamientoOut.model_validate(procesamiento)


@router.put("/{id}", response_model=ProcesamientoOut)
def editar(
    id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    datos: ProcesamientoEditarIn,
    repo: RepositorioDep,
) -> ProcesamientoOut:
    with errores_http():  # NoEncontrado -> 404, Conflicto (ya confirmado) -> 409
        procesamiento = editar_procesamiento_texto(repo, id, datos.texto)
    return ProcesamientoOut.model_validate(procesamiento)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def borrar(id: Annotated[int, Path(gt=0, le=2_147_483_647)], repo: RepositorioDep) -> None:
    with errores_http():
        borrar_procesamiento(repo, id)


@router.post("/{id}/confirmar", response_model=ConfirmacionOut)
def confirmar(
    id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    datos: ConfirmarHorasIn,
    repo: RepositorioDep,
) -> ConfirmacionOut:
    try:
        registro = confirmar_procesamiento(
            repo,
            procesamiento_id=id,
            item_id=datos.item_id,
            horas=datos.horas,
            fecha=datos.fecha,
            tarea_id=datos.tarea_id,
            rol_id=datos.rol_id,
            notas=datos.notas,
        )
    except ProcesamientoNoEncontradoError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (EstadoProcesamientoInvalidoError, CalculoCerradoError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (
        ItemNoEncontradoError,
        ItemNoPerteneceAlCalculoError,
        TareaNoEncontradaError,
        RolNoEncontradoError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc

    procesamiento = obtener_procesamiento(repo, id)
    if procesamiento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="El procesamiento no existe"
        )
    return ConfirmacionOut(
        procesamiento=ProcesamientoOut.model_validate(procesamiento),
        registro=RegistroHorasOut.model_validate(registro),
    )
