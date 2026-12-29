import unicodedata
from datetime import date

from sqlalchemy import ARRAY, Row, String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Material,
    Referencia,
    RegistroHoras,
    ReglaTiempo,
    Rol,
    Tarea,
    TipoTrabajo,
)

_VOCALES_TILDES = "áéíóúüñÁÉÍÓÚÜÑ"
_VOCALES_SIN_TILDES = "aeiouunAEIOUUN"


def listar_calculos(
    db: Session,
    *,
    estados: list[str] | None = None,
    fecha: date | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    tipo_trabajo: str | None = None,
    buscar: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[Row], dict[str, int]]:
    """Una página del listado y la cantidad por estado con los demás filtros aplicados."""
    filtros = _filtros(
        fecha=fecha,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        tipo_trabajo=tipo_trabajo,
        buscar=buscar,
    )
    conteo = {
        estado: cantidad
        for estado, cantidad in db.execute(
            select(Calculo.estado, func.count()).where(*filtros).group_by(Calculo.estado)
        )
    }

    tipos = (
        select(func.array_agg(TipoTrabajo.nombre.distinct()))
        .join(Item, Item.tipo_trabajo_id == TipoTrabajo.id)
        .where(Item.calculo_id == Calculo.id)
        .correlate(Calculo)
        .scalar_subquery()
    )
    # La original definitiva o, si todavía no se eligió, la última original.
    horas_estimadas = (
        select(func.coalesce(Estimacion.horas_ajustadas, Estimacion.total_horas))
        .where(Estimacion.calculo_id == Calculo.id, Estimacion.tipo == "original")
        .order_by(Estimacion.es_definitiva.desc(), Estimacion.id.desc())
        .limit(1)
        .correlate(Calculo)
        .scalar_subquery()
    )
    horas_reales = (
        select(func.sum(RegistroHoras.horas))
        .join(Item, Item.id == RegistroHoras.item_id)
        .where(Item.calculo_id == Calculo.id)
        .correlate(Calculo)
        .scalar_subquery()
    )
    if estados:
        filtros.append(Calculo.estado.in_(estados))
    stmt = (
        select(
            Calculo.id,
            Calculo.usuario_id,
            Calculo.nombre,
            Calculo.referencia,
            Calculo.fecha,
            Calculo.estado,
            Calculo.origen,
            func.coalesce(tipos, cast([], ARRAY(String))).label("tipos_trabajo"),
            horas_estimadas.label("horas_estimadas"),
            horas_reales.label("horas_reales"),
        )
        .where(*filtros)
        .order_by(Calculo.fecha.desc(), Calculo.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return list(db.execute(stmt)), conteo


def _sin_tildes_texto(valor: str) -> str:
    normalizado = unicodedata.normalize("NFD", valor)
    return "".join(c for c in normalizado if unicodedata.category(c) != "Mn")


def _filtros(
    *,
    fecha: date | None,
    fecha_desde: date | None,
    fecha_hasta: date | None,
    tipo_trabajo: str | None,
    buscar: str | None,
) -> list:
    condiciones = []
    if fecha:
        condiciones.append(Calculo.fecha == fecha)
    if fecha_desde:
        condiciones.append(Calculo.fecha >= fecha_desde)
    if fecha_hasta:
        condiciones.append(Calculo.fecha <= fecha_hasta)
    if tipo_trabajo:
        condiciones.append(
            select(Item.id)
            .join(TipoTrabajo, TipoTrabajo.id == Item.tipo_trabajo_id)
            .where(Item.calculo_id == Calculo.id, TipoTrabajo.nombre == tipo_trabajo)
            .exists()
        )
    if buscar and (termino := buscar.strip()):
        nombre = func.translate(Calculo.nombre, _VOCALES_TILDES, _VOCALES_SIN_TILDES)
        condiciones.append(
            or_(
                nombre.icontains(_sin_tildes_texto(termino), autoescape=True),
                Calculo.referencia.icontains(termino, autoescape=True),
            )
        )
    return condiciones


def agregar_calculo(db: Session, calculo: Calculo) -> None:
    db.add(calculo)
    db.flush()


def obtener_calculo_para_editar(db: Session, calculo_id: int) -> Calculo | None:
    # El bloqueo se mantiene hasta el commit y evita editar tras un cambio de estado concurrente.
    return db.get(Calculo, calculo_id, with_for_update=True)


def obtener_calculo_detalle(db: Session, calculo_id: int) -> Calculo | None:
    """Carga el cálculo con sus ítems/materiales y horas reales."""
    stmt = (
        select(Calculo)
        .where(Calculo.id == calculo_id)
        .options(
            selectinload(Calculo.items).selectinload(Item.materiales),
            selectinload(Calculo.items).selectinload(Item.registros_horas),
        )
    )
    return db.scalar(stmt)


def obtener_ultima_estimacion(db: Session, calculo_id: int) -> Estimacion | None:
    """La original definitiva o, si no hay, la última original. Nunca la retroactiva."""
    stmt = (
        select(Estimacion)
        .where(Estimacion.calculo_id == calculo_id, Estimacion.tipo == "original")
        .options(selectinload(Estimacion.detalles))
        .order_by(Estimacion.es_definitiva.desc(), Estimacion.id.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def obtener_contexto_estimacion(
    db: Session,
    *,
    detalles: list[DetalleEstimacion],
    items: list[Item],
) -> dict:
    tarea_ids = sorted({d.tarea_id for d in detalles})
    rol_ids = sorted({d.rol_id for d in detalles})
    regla_ids = sorted({d.regla_id for d in detalles if d.regla_id is not None})
    item_ids = sorted({d.item_id for d in detalles})
    material_ids = sorted({m.material_id for i in items for m in i.materiales})
    tipo_ids = sorted({i.tipo_trabajo_id for i in items})

    tareas = db.scalars(select(Tarea).where(Tarea.id.in_(tarea_ids))).all() if tarea_ids else []
    roles = db.scalars(select(Rol).where(Rol.id.in_(rol_ids))).all() if rol_ids else []
    tipos = (
        db.scalars(select(TipoTrabajo).where(TipoTrabajo.id.in_(tipo_ids))).all()
        if tipo_ids
        else []
    )
    materiales = (
        db.scalars(select(Material).where(Material.id.in_(material_ids))).all()
        if material_ids
        else []
    )
    reglas = (
        db.scalars(
            select(ReglaTiempo)
            .options(selectinload(ReglaTiempo.tarea))
            .where(ReglaTiempo.id.in_(regla_ids))
            .order_by(ReglaTiempo.tarea_id, ReglaTiempo.id)
        ).all()
        if regla_ids
        else []
    )

    referencias = []
    if detalles:
        estimacion_id = detalles[0].estimacion_id
        referencias = db.scalars(
            select(Referencia)
            .where(Referencia.estimacion_id == estimacion_id)
            .where(Referencia.item_id.in_(item_ids or [-1]))
            .order_by(Referencia.item_id, Referencia.posicion)
        ).all()

    hist_ids = sorted({r.item_historico_id for r in referencias})
    historicos = db.scalars(select(Item).where(Item.id.in_(hist_ids))).all() if hist_ids else []
    hist_calculo_ids = sorted({i.calculo_id for i in historicos})
    historico_calculos = (
        db.scalars(select(Calculo).where(Calculo.id.in_(hist_calculo_ids))).all()
        if hist_calculo_ids
        else []
    )

    return {
        "tareas": {t.id: t for t in tareas},
        "roles": {r.id: r for r in roles},
        "tipos": {t.id: t for t in tipos},
        "materiales": {m.id: m for m in materiales},
        "reglas": list(reglas),
        "referencias": list(referencias),
        "historicos": {i.id: i for i in historicos},
        "historico_calculos": {c.id: c for c in historico_calculos},
    }


def obtener_contexto_horas_reales(db: Session, items: list[Item]) -> dict:
    tarea_ids = sorted({rh.tarea_id for i in items for rh in i.registros_horas if rh.tarea_id})
    rol_ids = sorted({rh.rol_id for i in items for rh in i.registros_horas if rh.rol_id})
    tareas = db.scalars(select(Tarea).where(Tarea.id.in_(tarea_ids))).all() if tarea_ids else []
    roles = db.scalars(select(Rol).where(Rol.id.in_(rol_ids))).all() if rol_ids else []
    return {"tareas": {t.id: t for t in tareas}, "roles": {r.id: r for r in roles}}
