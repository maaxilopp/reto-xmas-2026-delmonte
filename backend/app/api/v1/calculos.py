from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.archivos import AlmacenamientoDep
from app.api.v1.dependencias import UsuarioActual
from app.api.v1.errores import errores_http
from app.api.v1.schemas.ajuste_horas import AjusteHorasIn, EstimacionAjustadaOut
from app.api.v1.schemas.calculo_items import (
    ItemCalculoIn,
    ItemCalculoOut,
    ItemMaterialIn,
    ItemMedidasIn,
)
from app.api.v1.schemas.calculos import (
    CalculoCrearIn,
    CalculoDetalleOut,
    CalculoIn,
    CalculoOut,
    CalculoResumenOut,
    CalculosPaginadosOut,
    DetalleEstimacionOut,
    EstimacionDetalleOut,
    ItemDetalleOut,
    MaterialItemOut,
    ReferenciaKNOut,
    RegistroHorasOut,
    ReglaTiempoAplicadaOut,
    TipoTrabajoItemOut,
)
from app.application.ajuste_horas import ajustar_horas
from app.application.borrar_calculo import borrar_calculo
from app.application.items_calculo import (
    actualizar_medidas_item,
    agregar_item_a_calculo,
    asociar_material_a_item,
)
from app.domain.derivados_item import (
    ENTERO_MAX,
    EstadoInvalidoError,
    RecursoNoEncontrado,
    ValorInvalidoError,
)
from app.domain.horas import sumar
from app.infrastructure.db.models import Calculo
from app.infrastructure.db.repositorios.calculo_item_repositorio import (
    CalculoItemRepositorio,
)
from app.infrastructure.db.repositorios.calculos import (
    agregar_calculo,
    listar_calculos,
    obtener_calculo_detalle,
    obtener_calculo_para_editar,
    obtener_contexto_estimacion,
    obtener_contexto_horas_reales,
    obtener_ultima_estimacion,
)
from app.infrastructure.db.repositorios.estimaciones import EstimacionRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/calculos", tags=["calculos"])
IdRuta = Annotated[int, Path(gt=0, le=ENTERO_MAX)]

ESTADOS = ("en_cotizacion", "aprobado", "en_curso", "terminado", "rechazado")
_ESTADO = f"({'|'.join(ESTADOS)})"


@router.get("", response_model=CalculosPaginadosOut)
def get_calculos(
    db: Annotated[Session, Depends(get_db)],
    estado: Annotated[
        str | None,
        Query(
            description="Uno o varios estados separados por coma. Ej.: aprobado,en_curso",
            pattern=rf"^{_ESTADO}(,{_ESTADO})*$",
        ),
    ] = None,
    fecha: Annotated[
        date | None, Query(description="Filtrar por fecha exacta (YYYY-MM-DD)")
    ] = None,
    fecha_desde: Annotated[date | None, Query(description="Desde esta fecha, inclusive")] = None,
    fecha_hasta: Annotated[date | None, Query(description="Hasta esta fecha, inclusive")] = None,
    tipo_trabajo: Annotated[
        str | None,
        Query(
            description="Nombre del tipo de trabajo de alguno de sus ítems",
            max_length=120,
            pattern=r"^[^\x00]*$",
        ),
    ] = None,
    q: Annotated[
        str | None,
        Query(
            description="Buscar por nombre o referencia",
            max_length=120,
            pattern=r"^[^\x00]*$",
        ),
    ] = None,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> CalculosPaginadosOut:
    items, conteo = listar_calculos(
        db,
        estados=estado.split(",") if estado else None,
        fecha=fecha,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        tipo_trabajo=tipo_trabajo,
        buscar=q,
        page=page,
        size=size,
    )
    pedidos = set(estado.split(",")) if estado else set(ESTADOS)
    return CalculosPaginadosOut(
        items=[CalculoResumenOut.model_validate(fila) for fila in items],
        total=sum(conteo.get(e, 0) for e in pedidos),
        page=page,
        size=size,
        conteo_por_estado={e: conteo.get(e, 0) for e in ESTADOS},
    )


Db = Annotated[Session, Depends(get_db)]


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_calculo(datos: CalculoCrearIn, db: Db, usuario: UsuarioActual) -> CalculoOut:
    calculo = Calculo(**datos.model_dump(), usuario_id=usuario.id)
    agregar_calculo(db, calculo)
    db.commit()
    return CalculoOut.model_validate(calculo)


@router.put(
    "/{id}",
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Cálculo terminado o rechazado"},
    },
)
def editar_calculo(
    id: Annotated[int, Path(gt=0, le=2_147_483_647)], datos: CalculoIn, db: Db
) -> CalculoOut:
    calculo = obtener_calculo_para_editar(db, id)
    if calculo is None:
        raise HTTPException(status_code=404, detail="El cálculo no existe")
    if calculo.estado in {"terminado", "rechazado"}:
        raise HTTPException(
            status_code=409, detail=f"No se puede editar un cálculo en estado {calculo.estado}"
        )

    calculo.nombre = datos.nombre
    calculo.referencia = datos.referencia
    calculo.origen = datos.origen
    calculo.fecha = datos.fecha
    calculo.distancia_km = datos.distancia_km
    db.commit()
    return CalculoOut.model_validate(calculo)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Solo se borran cálculos en cotización"},
    },
)
def eliminar_calculo(id: IdRuta, db: Db, almacenamiento: AlmacenamientoDep) -> None:
    with errores_http():  # NoEncontrado -> 404, Conflicto -> 409
        borrar_calculo(db, id, almacenamiento)


@router.get(
    "/{id}",
    response_model=CalculoDetalleOut,
    responses={404: {"description": "Cálculo inexistente"}},
)
def obtener_calculo(id: IdRuta, db: Db) -> CalculoDetalleOut:
    calculo = obtener_calculo_detalle(db, id)
    if calculo is None:
        raise HTTPException(status_code=404, detail="El cálculo no existe")

    ctx_horas = obtener_contexto_horas_reales(db, calculo.items)
    # Para nombres de tipo/material en items necesitamos contexto aunque no haya estimación.
    estimacion = obtener_ultima_estimacion(db, calculo.id)
    ctx_est = obtener_contexto_estimacion(
        db,
        detalles=(estimacion.detalles if estimacion else []),
        items=calculo.items,
    )

    tipos = ctx_est["tipos"]
    materiales = ctx_est["materiales"]
    items_out = []
    for item in sorted(calculo.items, key=lambda i: (i.nro_item, i.id)):
        detalles = [d for d in estimacion.detalles if d.item_id == item.id] if estimacion else []
        hay_ajuste = any(d.horas_ajustadas is not None for d in detalles)
        items_out.append(
            ItemDetalleOut(
                id=item.id,
                nro_item=item.nro_item,
                tipo_trabajo=TipoTrabajoItemOut.model_validate(tipos[item.tipo_trabajo_id]),
                nombre=item.nombre,
                cantidad=item.cantidad,
                ancho_m=item.ancho_m,
                alto_m=item.alto_m,
                complejidad=item.complejidad,
                proceso_soldadura=item.proceso_soldadura,
                tipo_cordon=item.tipo_cordon,
                terminacion=item.terminacion,
                tercerizado=item.tercerizado or [],
                caracteristicas=item.caracteristicas or {},
                lleva_colocacion=item.lleva_colocacion,
                altura_colocacion_m=item.altura_colocacion_m,
                peso_kg=item.peso_kg,
                metros_perfil=item.metros_perfil,
                cantidad_barras=item.cantidad_barras,
                m2_chapa=item.m2_chapa,
                superficie_m2=item.superficie_m2,
                n_cortes=item.n_cortes,
                perforaciones=item.perforaciones,
                uniones=item.uniones,
                metros_soldadura=item.metros_soldadura,
                cant_herrajes=item.cant_herrajes,
                anclajes=item.anclajes,
                registro_completo=item.registro_completo,
                horas_sugeridas=sumar(d.horas_sugeridas for d in detalles),
                horas_ajustadas=sumar(
                    d.horas_sugeridas if d.horas_ajustadas is None else d.horas_ajustadas
                    for d in detalles
                )
                if hay_ajuste
                else None,
                horas_reales=sumar(r.horas for r in item.registros_horas),
                materiales=[
                    MaterialItemOut(
                        material_id=m.material_id,
                        nombre=materiales.get(m.material_id).nombre
                        if materiales.get(m.material_id)
                        else None,
                        cantidad=m.cantidad,
                    )
                    for m in item.materiales
                ],
            )
        )

    estimacion_out = None
    if estimacion is not None:
        items_by_id = {i.id: i for i in calculo.items}
        tareas = ctx_est["tareas"]
        roles = ctx_est["roles"]
        detalles_out = []
        for d in sorted(estimacion.detalles, key=lambda x: (x.item_id, x.tarea_id, x.rol_id, x.id)):
            item = items_by_id.get(d.item_id)
            tarea = tareas.get(d.tarea_id)
            rol = roles.get(d.rol_id)
            detalles_out.append(
                DetalleEstimacionOut(
                    id=d.id,
                    item_id=d.item_id,
                    item_nro=item.nro_item if item else None,
                    item_nombre=item.nombre if item else None,
                    tarea_id=d.tarea_id,
                    tarea_nombre=tarea.nombre if tarea else None,
                    rol_id=d.rol_id,
                    rol_nombre=rol.nombre if rol else None,
                    regla_id=d.regla_id,
                    explicacion=d.explicacion,
                    horas_reglas=d.horas_reglas,
                    factor_analogia=d.factor_analogia,
                    horas_sugeridas=d.horas_sugeridas,
                    horas_ajustadas=d.horas_ajustadas,
                    motivo_ajuste=d.motivo_ajuste,
                    horas_min=d.horas_min,
                    horas_max=d.horas_max,
                    metodo=d.metodo,
                )
            )

        reglas_out = [
            ReglaTiempoAplicadaOut(
                id=r.id,
                tarea_id=r.tarea_id,
                tarea_nombre=r.tarea.nombre
                if r.tarea
                else (tareas.get(r.tarea_id).nombre if tareas.get(r.tarea_id) else None),
                se_cuenta_por=r.se_cuenta_por,
                condicion=r.condicion,
                preparacion_min=r.preparacion_min,
                min_oficial=r.min_oficial,
                min_medio_oficial=r.min_medio_oficial,
                min_peon=r.min_peon,
                activa=r.activa,
                estado_medicion=getattr(r, "estado_medicion", None),
            )
            for r in ctx_est["reglas"]
        ]

        historicos = ctx_est["historicos"]
        hist_calculos = ctx_est["historico_calculos"]
        refs_out = []
        for ref in ctx_est["referencias"]:
            hist_item = historicos.get(ref.item_historico_id)
            hist_calc = hist_calculos.get(hist_item.calculo_id) if hist_item else None
            refs_out.append(
                ReferenciaKNOut(
                    item_id=ref.item_id,
                    item_historico_id=ref.item_historico_id,
                    item_historico_nombre=hist_item.nombre if hist_item else None,
                    calculo_historico_id=hist_item.calculo_id if hist_item else None,
                    calculo_historico_nombre=hist_calc.nombre if hist_calc else None,
                    similitud=ref.similitud,
                    ratio=ref.ratio,
                    posicion=ref.posicion,
                )
            )

        estimacion_out = EstimacionDetalleOut(
            id=estimacion.id,
            calculo_id=estimacion.calculo_id,
            creado_en=estimacion.creado_en,
            margen_error_pct=estimacion.margen_error_pct,
            tipo=estimacion.tipo,
            es_definitiva=estimacion.es_definitiva,
            version_reglas=estimacion.version_reglas,
            version_modelo=estimacion.version_modelo,
            metodo=estimacion.metodo,
            aviso=estimacion.aviso,
            confianza=estimacion.confianza,
            horas_min=estimacion.horas_min,
            horas_max=estimacion.horas_max,
            total_horas=estimacion.total_horas,
            horas_ajustadas=estimacion.horas_ajustadas,
            motivo_ajuste=estimacion.motivo_ajuste,
            detalles=detalles_out,
            reglas_aplicadas=reglas_out,
            referencias_knn=refs_out,
        )

    horas_reales_out = []
    items_by_id = {i.id: i for i in calculo.items}
    tareas_hr = ctx_horas["tareas"]
    roles_hr = ctx_horas["roles"]
    for item in sorted(calculo.items, key=lambda i: (i.nro_item, i.id)):
        for rh in sorted(item.registros_horas, key=lambda x: (x.fecha, x.nro_registro)):
            tarea = tareas_hr.get(rh.tarea_id) if rh.tarea_id else None
            rol = roles_hr.get(rh.rol_id) if rh.rol_id else None
            horas_reales_out.append(
                RegistroHorasOut(
                    nro_registro=rh.nro_registro,
                    item_id=rh.item_id,
                    item_nro=item.nro_item,
                    item_nombre=item.nombre,
                    tarea_id=rh.tarea_id,
                    tarea_nombre=tarea.nombre if tarea else None,
                    rol_id=rh.rol_id,
                    rol_nombre=rol.nombre if rol else None,
                    horas=rh.horas,
                    fecha=rh.fecha,
                    fuente=rh.fuente,
                    es_medido=rh.es_medido,
                    registrado_en=rh.registrado_en,
                    notas=rh.notas,
                )
            )

    return CalculoDetalleOut(
        id=calculo.id,
        usuario_id=calculo.usuario_id,
        nombre=calculo.nombre,
        referencia=calculo.referencia,
        fecha=calculo.fecha,
        estado=calculo.estado,
        origen=calculo.origen,
        distancia_km=calculo.distancia_km,
        creado_en=calculo.creado_en,
        items=items_out,
        ultima_estimacion=estimacion_out,
        horas_reales=horas_reales_out,
    )


@router.post(
    "/{id}/items",
    response_model=ItemCalculoOut,
    status_code=status.HTTP_201_CREATED,
)
def crear_item(
    id: IdRuta,
    payload: ItemCalculoIn,
    db: Db,
) -> ItemCalculoOut:
    repo = CalculoItemRepositorio(db)
    try:
        item = agregar_item_a_calculo(
            repo,
            calculo_id=id,
            tipo_trabajo_id=payload.tipo_trabajo_id,
            nombre=payload.nombre,
            cantidad=payload.cantidad,
            complejidad=payload.complejidad,
            ancho_m=payload.ancho_m,
            alto_m=payload.alto_m,
            proceso_soldadura=payload.proceso_soldadura,
            tipo_cordon=payload.tipo_cordon,
            terminacion=payload.terminacion,
            tercerizado=payload.tercerizado,
            caracteristicas=payload.caracteristicas,
            lleva_colocacion=payload.lleva_colocacion,
            altura_colocacion_m=payload.altura_colocacion_m,
            peso_kg=payload.peso_kg,
            metros_perfil=payload.metros_perfil,
            cantidad_barras=payload.cantidad_barras,
            m2_chapa=payload.m2_chapa,
            superficie_m2=payload.superficie_m2,
            n_cortes=payload.n_cortes,
            perforaciones=payload.perforaciones,
            uniones=payload.uniones,
            metros_soldadura=payload.metros_soldadura,
            cant_herrajes=payload.cant_herrajes,
            anclajes=payload.anclajes,
            registro_completo=payload.registro_completo,
        )
    except RecursoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EstadoInvalidoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValorInvalidoError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ItemCalculoOut.model_validate(item)


@router.post(
    "/{id}/items/{item_id}/materiales",
    response_model=ItemCalculoOut,
    status_code=status.HTTP_201_CREATED,
)
def asociar_material(
    id: IdRuta,
    item_id: IdRuta,
    payload: ItemMaterialIn,
    db: Db,
) -> ItemCalculoOut:
    repo = CalculoItemRepositorio(db)
    try:
        item = asociar_material_a_item(
            repo,
            calculo_id=id,
            item_id=item_id,
            material_id=payload.material_id,
            cantidad=payload.cantidad,
        )
    except RecursoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EstadoInvalidoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValorInvalidoError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ItemCalculoOut.model_validate(item)


@router.patch(
    "/{id}/items/{item_id}/medidas",
    response_model=ItemCalculoOut,
)
def modificar_medidas(
    id: IdRuta,
    item_id: IdRuta,
    payload: ItemMedidasIn,
    db: Db,
) -> ItemCalculoOut:
    repo = CalculoItemRepositorio(db)
    campos_enviados = payload.model_fields_set
    try:
        item = actualizar_medidas_item(
            repo,
            calculo_id=id,
            item_id=item_id,
            ancho_m=payload.ancho_m,
            alto_m=payload.alto_m,
            actualizar_ancho="ancho_m" in campos_enviados,
            actualizar_alto="alto_m" in campos_enviados,
        )
    except RecursoNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EstadoInvalidoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValorInvalidoError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return ItemCalculoOut.model_validate(item)


@router.put(
    "/{id}/horas",
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Cálculo cerrado o sin estimación"},
        422: {"description": "Sin motivo, horas inválidas o detalle ajeno a la estimación"},
    },
)
def ajustar_horas_calculo(id: IdRuta, datos: AjusteHorasIn, db: Db) -> EstimacionAjustadaOut:
    with errores_http():
        estimacion = ajustar_horas(
            EstimacionRepositorio(db),
            id,
            datos.motivo,
            {d.id: d.horas for d in datos.detalles},
            datos.total_horas,
        )
    return EstimacionAjustadaOut.model_validate(estimacion)
