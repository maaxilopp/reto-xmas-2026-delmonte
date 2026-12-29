from decimal import Decimal
from typing import Any

from app.domain.derivados_item import (
    EntradaMaterialDerivado,
    EstadoInvalidoError,
    RecursoNoEncontrado,
    ValorInvalidoError,
    calcular_superficie_m2,
    calcular_valores_derivados,
    validar_caracteristicas,
)
from app.infrastructure.db.models.calculo import Item
from app.infrastructure.db.repositorios.calculo_item_repositorio import (
    CalculoItemRepositorio,
)

ESTADOS_CERRADOS = {"terminado", "rechazado"}


def _verificar_calculo_editable(repo: CalculoItemRepositorio, calculo_id: int):
    # Bloquea el cálculo hasta el commit: serializa altas de ítems/materiales y cambios de estado.
    calculo = repo.obtener_calculo(calculo_id)
    if calculo is None:
        raise RecursoNoEncontrado(f"No existe el cálculo con id={calculo_id}")
    if calculo.estado in ESTADOS_CERRADOS:
        raise EstadoInvalidoError(f"No se pueden modificar ítems de un cálculo {calculo.estado}")
    return calculo


def _recalcular_desde_materiales(repo: CalculoItemRepositorio, item: Item) -> Item:
    entradas = [
        EntradaMaterialDerivado(
            cantidad=asoc.cantidad,
            familia=asoc.material.familia,
            unidad=asoc.material.unidad,
            subfamilia=asoc.material.subfamilia,
            peso_kg_m=asoc.material.peso_kg_m,
            largo_barra_m=asoc.material.largo_barra_m,
        )
        for asoc in item.materiales
    ]
    d = calcular_valores_derivados(
        cantidad_item=item.cantidad, ancho_m=item.ancho_m, alto_m=item.alto_m, materiales=entradas
    )
    # Solo se pisan los valores que los materiales aportan: lo cargado a mano se respeta.
    derivados = {
        "m2_chapa": d.m2_chapa,
        "peso_kg": d.peso_kg,
        "metros_perfil": d.metros_perfil,
        "cantidad_barras": d.cantidad_barras,
        "cant_herrajes": d.cant_herrajes,
        "herrajes_por_subfamilia": d.herrajes_por_subfamilia,
    }
    # `uniones` explícitas (las mandó quien cargó el ítem) no se pisan.
    if not item.uniones_manual:
        derivados["uniones"] = d.uniones
    return repo.guardar_derivados(item, {k: v for k, v in derivados.items() if v is not None})


def agregar_item_a_calculo(
    repo: CalculoItemRepositorio,
    *,
    calculo_id: int,
    tipo_trabajo_id: int,
    nombre: str,
    cantidad: int,
    complejidad: str = "intermedio",
    ancho_m: Decimal | None = None,
    alto_m: Decimal | None = None,
    proceso_soldadura: str | None = None,
    tipo_cordon: str | None = None,
    terminacion: str | None = None,
    tercerizado: list[str] | None = None,
    caracteristicas: dict[str, Any] | None = None,
    lleva_colocacion: bool = False,
    altura_colocacion_m: Decimal | None = None,
    peso_kg: Decimal | None = None,
    metros_perfil: Decimal | None = None,
    cantidad_barras: int | None = None,
    m2_chapa: Decimal | None = None,
    superficie_m2: Decimal | None = None,
    n_cortes: int | None = None,
    perforaciones: int | None = None,
    uniones: int | None = None,
    metros_soldadura: Decimal | None = None,
    cant_herrajes: int | None = None,
    anclajes: int | None = None,
    registro_completo: bool = False,
) -> Item:
    _verificar_calculo_editable(repo, calculo_id)

    tipo = repo.obtener_tipo_trabajo(tipo_trabajo_id)
    if tipo is None:
        raise RecursoNoEncontrado(f"No existe el tipo de trabajo con id={tipo_trabajo_id}")
    if not tipo.activo:
        raise ValorInvalidoError(f"El tipo de trabajo '{tipo.codigo}' está inactivo")

    caract_limpias = validar_caracteristicas(tipo.codigo, dict(caracteristicas or {}))

    sup_calculada = (
        superficie_m2
        if superficie_m2 is not None
        else calcular_superficie_m2(
            cantidad_item=cantidad,
            ancho_m=ancho_m,
            alto_m=alto_m,
        )
    )

    return repo.crear_item(
        calculo_id=calculo_id,
        tipo_trabajo_id=tipo_trabajo_id,
        nombre=nombre,
        cantidad=cantidad,
        complejidad=complejidad,
        ancho_m=ancho_m,
        alto_m=alto_m,
        proceso_soldadura=proceso_soldadura,
        tipo_cordon=tipo_cordon,
        terminacion=terminacion,
        tercerizado=list(tercerizado or []),
        caracteristicas=caract_limpias,
        lleva_colocacion=lleva_colocacion,
        altura_colocacion_m=altura_colocacion_m,
        peso_kg=peso_kg,
        metros_perfil=metros_perfil,
        cantidad_barras=cantidad_barras,
        m2_chapa=m2_chapa,
        superficie_m2=sup_calculada,
        n_cortes=n_cortes,
        perforaciones=perforaciones,
        uniones=uniones,
        metros_soldadura=metros_soldadura,
        cant_herrajes=cant_herrajes,
        anclajes=anclajes,
        registro_completo=registro_completo,
        uniones_manual=uniones is not None,
    )


def asociar_material_a_item(
    repo: CalculoItemRepositorio,
    *,
    calculo_id: int,
    item_id: int,
    material_id: int,
    cantidad: Decimal,
) -> Item:
    _verificar_calculo_editable(repo, calculo_id)

    item = repo.obtener_item_en_calculo(calculo_id=calculo_id, item_id=item_id)
    if item is None:
        raise RecursoNoEncontrado(
            f"No existe el ítem con id={item_id} en el cálculo id={calculo_id}"
        )

    material = repo.obtener_material(material_id)
    if material is None:
        raise RecursoNoEncontrado(f"No existe el material con id={material_id}")
    if not material.activo:
        raise ValorInvalidoError(f"El material '{material.nombre}' está inactivo")

    repo.asociar_o_actualizar_material(item, material_id=material_id, cantidad=cantidad)
    item_actualizado = repo.obtener_item_en_calculo(calculo_id=calculo_id, item_id=item_id)
    assert item_actualizado is not None
    return _recalcular_desde_materiales(repo, item_actualizado)


def actualizar_medidas_item(
    repo: CalculoItemRepositorio,
    *,
    calculo_id: int,
    item_id: int,
    ancho_m: Decimal | None,
    alto_m: Decimal | None,
    actualizar_ancho: bool = True,
    actualizar_alto: bool = True,
) -> Item:
    _verificar_calculo_editable(repo, calculo_id)

    item = repo.obtener_item_en_calculo(calculo_id=calculo_id, item_id=item_id)
    if item is None:
        raise RecursoNoEncontrado(
            f"No existe el ítem con id={item_id} en el cálculo id={calculo_id}"
        )

    if not (actualizar_ancho or actualizar_alto):
        return item  # nada que cambiar: no se toca ningún dato cargado

    if actualizar_ancho:
        item.ancho_m = ancho_m
    if actualizar_alto:
        item.alto_m = alto_m
    superficie = calcular_superficie_m2(
        cantidad_item=item.cantidad, ancho_m=item.ancho_m, alto_m=item.alto_m
    )
    return repo.guardar_derivados(item, {} if superficie is None else {"superficie_m2": superficie})
