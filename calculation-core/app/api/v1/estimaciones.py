from dataclasses import asdict, replace
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.v1.schemas import (
    EstimacionCalculoOut,
    EstimacionIn,
    EstimacionOut,
    ItemIn,
    TareaIn,
)
from app.application.estimar import (
    ItemAEstimar,
    estimar,
    estimar_calculo,
    multiplicador_tipologia,
)
from app.core.config import settings
from app.domain.estimacion import Regla, factor_con_tipologia
from app.infrastructure.db.lectura_reglas import ContextoReglasDb, LectorReglasDb
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["estimaciones"])
Db = Annotated[Session, Depends(get_db)]


@router.post("/estimaciones", response_model=EstimacionOut | EstimacionCalculoOut)
def crear_estimacion(body: EstimacionIn, db: Db) -> EstimacionOut | EstimacionCalculoOut:
    if body.items is not None:
        return _estimar_calculo(body, db)
    ids = [tarea.regla_id for tarea in body.tareas if tarea.regla_id is not None]
    # Los parámetros se leen siempre: una tarea manual de soldadura debe dar el mismo
    # rango sola que junto a una regla de la base.
    lector = LectorReglasDb(db)
    contexto = lector.leer_reglas_por_ids(ids) if ids else lector.leer_contexto()
    item, tareas = _armar_tareas(body.tareas, body.item, lector, contexto)

    margen = body.margen_error_pct
    if margen is None:
        margen = lector.obtener_float_parametro(
            contexto.parametros,
            "margen_error_pct",
            settings.margen_error_pct_default,
        )

    resultado = estimar(
        tareas,
        margen,
        item=item,
        distancia_km=body.distancia_km,
        parametros=contexto.parametros,
    )
    return EstimacionOut(**asdict(resultado), parcial=resultado.parcial)


def _armar_tareas(
    tareas_in: list[TareaIn],
    item_in: ItemIn | None,
    lector: LectorReglasDb,
    contexto: ContextoReglasDb,
) -> tuple[dict | None, list[tuple[Regla, float | None]]]:
    """Reglas a calcular de un ítem: las pedidas, o todas las activas si no hay tareas."""
    item = item_in.model_dump(exclude={"id", "tareas"}) if item_in is not None else None
    tipologia = multiplicador_tipologia(
        item, lambda: lector.obtener_factor_tipologia(contexto.parametros)
    )
    tareas: list[tuple[Regla, float | None]] = []
    if tareas_in:
        reglas_por_id = {
            regla.regla.regla_id: regla
            for regla in contexto.reglas
            if regla.regla.regla_id is not None
        }
        for tarea in tareas_in:
            if tarea.regla_id is not None:
                regla_db = reglas_por_id.get(tarea.regla_id)
                if regla_db is None or regla_db.regla.activa is False:
                    raise HTTPException(
                        status_code=422, detail="La regla no existe o está inactiva"
                    )
                factor = _factor(tarea, item_in, lector, contexto)
                factor = factor_con_tipologia(
                    factor,
                    regla_db.rubro,
                    "factor_complejidad" in tarea.model_fields_set,
                    tipologia,
                )
                regla = replace(regla_db.regla, factor_complejidad=factor)
            else:
                roles = tarea.minutos_por_rol()
                regla = Regla(
                    tarea.tiempo_fijo_min,
                    sum(roles.values()) if roles else tarea.minutos_por_unidad,
                    tarea.factor_complejidad,
                    se_cuenta_por=tarea.se_cuenta_por,
                    tarea=tarea.tarea,
                    minutos_por_rol=roles,
                )
            tareas.append((regla, tarea.cantidad))
    else:
        # El backend mandó solo el ítem: se aplican todas las reglas activas.
        factor = (
            lector.obtener_factor_complejidad(contexto.parametros, item_in.complejidad)
            if item_in is not None
            else 1.0
        )
        for regla_db in contexto.reglas:
            factor_regla = factor_con_tipologia(factor, regla_db.rubro, False, tipologia)
            tareas.append((replace(regla_db.regla, factor_complejidad=factor_regla), None))
    return item, tareas


def _estimar_calculo(body: EstimacionIn, db: Session) -> EstimacionCalculoOut:
    lector = LectorReglasDb(db)
    ids = [t.regla_id for i in body.items for t in i.tareas if t.regla_id is not None]
    # Un ítem sin tareas usa todas las reglas activas: hay que leerlas todas.
    todas = any(not i.tareas for i in body.items)
    contexto = lector.leer_contexto() if todas or not ids else lector.leer_reglas_por_ids(ids)
    items = []
    for i in body.items:
        item, tareas = _armar_tareas(i.tareas, i, lector, contexto)
        items.append(ItemAEstimar(i.id, item, tareas))
    resultado = estimar_calculo(items, body.distancia_km, contexto.parametros)
    salida = asdict(resultado)
    salida["items"] = [
        {
            **i["resultado"],
            "id": i["id"],
            "parcial": i["parcial"],
            "traslado_asignado": i["traslado_asignado"],
        }
        for i in salida["items"]
    ]
    return EstimacionCalculoOut(**salida)


def _factor(
    tarea: TareaIn,
    item: ItemIn | None,
    lector: LectorReglasDb,
    contexto: ContextoReglasDb,
) -> float:
    """El factor explícito manda; si no, sale del parámetro de complejidad del ítem."""
    if "factor_complejidad" in tarea.model_fields_set:
        return tarea.factor_complejidad
    if item is not None and item.complejidad:
        return lector.obtener_factor_complejidad(contexto.parametros, item.complejidad)
    return tarea.factor_complejidad
