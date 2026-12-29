from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.v1.schemas.registro_horas import (
    RegistroHorasIn,
    RegistroHorasOut,
    RegistroHorasUpdate,
    RegistrosPaginadosOut,
)
from app.core.config import settings
from app.domain.horas import jornales_a_horas
from app.infrastructure.db.models.calculo import Calculo
from app.infrastructure.db.repositorios import registro_horas as repo


def _exigir_calculo_modificable(db: Session, calculo_id: int) -> None:
    calculo = db.get(Calculo, calculo_id)
    if calculo is not None and calculo.estado in {"terminado", "rechazado"}:
        raise HTTPException(
            status_code=409,
            detail=f"No se pueden modificar horas de un cálculo en estado {calculo.estado}",
        )


def _resolver_horas(
    data: RegistroHorasIn | RegistroHorasUpdate, actual: Decimal | None = None
) -> Decimal:
    if data.horas is not None:
        return data.horas
    if data.jornales is not None:
        return jornales_a_horas(data.jornales, settings.horas_por_jornada)
    if actual is None:
        raise HTTPException(status_code=422, detail="Indicá la cantidad de horas o jornales")
    return actual


def _validar_referencias(db: Session, *, rol_id: int | None, tarea_id: int | None) -> None:
    if rol_id is not None and repo.obtener_rol(db, rol_id) is None:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    if tarea_id is not None and repo.obtener_tarea(db, tarea_id) is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")


def crear_registro_horas(db: Session, item_id: int, data: RegistroHorasIn) -> RegistroHorasOut:
    item = repo.obtener_item(db, item_id, bloquear=True)
    if item is None:
        raise HTTPException(status_code=404, detail="Ítem no encontrado")
    _exigir_calculo_modificable(db, item.calculo_id)
    _validar_referencias(db, rol_id=data.rol_id, tarea_id=data.tarea_id)

    registro = repo.crear_registro(
        db,
        item_id=item.id,
        rol_id=data.rol_id,
        tarea_id=data.tarea_id,
        horas=_resolver_horas(data),
        fecha=data.fecha,
        fuente=data.fuente,
        es_medido=data.es_medido,
        notas=data.notas,
    )
    return RegistroHorasOut.model_validate(registro)


def listar_registros_calculo(
    db: Session, calculo_id: int, *, page: int, size: int
) -> RegistrosPaginadosOut:
    if not repo.calculo_existe(db, calculo_id):
        raise HTTPException(status_code=404, detail="Cálculo no encontrado")
    items, total = repo.listar_por_calculo(db, calculo_id=calculo_id, page=page, size=size)
    return RegistrosPaginadosOut(
        items=[RegistroHorasOut.model_validate(r) for r in items],
        total=total,
        page=page,
        size=size,
    )


def obtener_registro_horas(db: Session, item_id: int, nro_registro: int) -> RegistroHorasOut:
    registro = repo.obtener_registro(db, item_id, nro_registro)
    if registro is None:
        raise HTTPException(status_code=404, detail="Registro de horas no encontrado")
    return RegistroHorasOut.model_validate(registro)


def actualizar_registro_horas(
    db: Session, item_id: int, nro_registro: int, data: RegistroHorasUpdate
) -> RegistroHorasOut:
    registro = repo.obtener_registro(db, item_id, nro_registro)
    if registro is None:
        raise HTTPException(status_code=404, detail="Registro de horas no encontrado")
    _exigir_calculo_modificable(db, repo.obtener_item(db, item_id).calculo_id)

    if data.rol_id is not None:
        _validar_referencias(db, rol_id=data.rol_id, tarea_id=None)
        registro.rol_id = data.rol_id
    if "tarea_id" in data.model_fields_set:
        _validar_referencias(db, rol_id=None, tarea_id=data.tarea_id)
        registro.tarea_id = data.tarea_id
    if data.horas is not None or data.jornales is not None:
        registro.horas = _resolver_horas(data, actual=registro.horas)
    if data.fecha is not None:
        registro.fecha = data.fecha
    if data.fuente is not None:
        registro.fuente = data.fuente
    if data.es_medido is not None:
        registro.es_medido = data.es_medido
    if "notas" in data.model_fields_set:
        registro.notas = data.notas

    return RegistroHorasOut.model_validate(repo.guardar_registro(db, registro))


def eliminar_registro_horas(db: Session, item_id: int, nro_registro: int) -> None:
    registro = repo.obtener_registro(db, item_id, nro_registro)
    if registro is None:
        raise HTTPException(status_code=404, detail="Registro de horas no encontrado")
    _exigir_calculo_modificable(db, repo.obtener_item(db, item_id).calculo_id)
    repo.eliminar_registro(db, registro)
