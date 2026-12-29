from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.api.v1.schemas.calculos_historicos import CalculoHistoricoIn, ItemHistoricoIn
from app.domain.derivados_item import ValorInvalidoError, validar_caracteristicas
from app.infrastructure.db.models import (
    Calculo,
    Item,
    Lleva,
    Material,
    RegistroHoras,
    Rol,
    Tarea,
    TipoTrabajo,
)


class DatosHistoricosInvalidos(ValueError):
    """La obra contiene referencias inexistentes o características inválidas."""


def _validar_ids(
    db: Session, columna: InstrumentedAttribute[int], ids: set[int], nombre: str
) -> None:
    if ids and (faltantes := ids - set(db.scalars(select(columna).where(columna.in_(ids))))):
        detalle = ", ".join(map(str, sorted(faltantes)))
        raise DatosHistoricosInvalidos(f"{nombre} inexistente: {detalle}")


def _validar_caracteristicas(item: ItemHistoricoIn, tipo: str, numero: int) -> None:
    try:
        validar_caracteristicas(tipo, item.caracteristicas)
    except ValorInvalidoError as error:
        raise DatosHistoricosInvalidos(f"Ítem {numero}: {error}") from error


def cargar_calculos_historicos(
    db: Session, calculos: list[CalculoHistoricoIn], usuario_id: int
) -> list[int]:
    try:
        obras = [_armar_calculo(db, datos, usuario_id) for datos in calculos]
        db.add_all(obras)
        db.flush()
        ids = [obra.id for obra in obras]
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise DatosHistoricosInvalidos("Una referencia de la obra ya no existe") from error
        raise
    return ids


def _armar_calculo(db: Session, datos: CalculoHistoricoIn, usuario_id: int) -> Calculo:
    tipos = {
        tipo.id: tipo.codigo
        for tipo in db.scalars(
            select(TipoTrabajo).where(
                TipoTrabajo.id.in_({item.tipo_trabajo_id for item in datos.items})
            )
        )
    }
    materiales = {material.material_id for item in datos.items for material in item.materiales}
    registros = [registro for item in datos.items for registro in item.registros_horas]
    roles = {registro.rol_id for registro in registros if registro.rol_id is not None}
    tareas = {registro.tarea_id for registro in registros if registro.tarea_id is not None}
    _validar_ids(db, Material.id, materiales, "Material")
    _validar_ids(db, Rol.id, roles, "Rol")
    _validar_ids(db, Tarea.id, tareas, "Tarea")

    calculo = Calculo(
        **datos.model_dump(exclude={"items"}), estado="terminado", usuario_id=usuario_id
    )
    for numero, item in enumerate(datos.items, 1):
        tipo = tipos.get(item.tipo_trabajo_id)
        if tipo is None:
            raise DatosHistoricosInvalidos(f"Ítem {numero}: tipo de trabajo inexistente")
        _validar_caracteristicas(item, tipo, numero)
        calculo.items.append(
            Item(
                **item.model_dump(exclude={"materiales", "registros_horas"}),
                nro_item=numero,
                materiales=[Lleva(**m.model_dump()) for m in item.materiales],
                registros_horas=[
                    RegistroHoras(**registro.model_dump(), nro_registro=nro)
                    for nro, registro in enumerate(item.registros_horas, 1)
                ],
            )
        )
    return calculo
