"""HU13: ajustar a mano las horas de la estimación, con motivo.

Las horas que devolvió el motor (`horas_reglas`, `horas_sugeridas`) no se tocan: el ajuste va
en `horas_ajustadas` y cada cambio queda en el historial con el valor anterior y el nuevo.
"""

from decimal import Decimal

from app.application.errores import Conflicto, DatosInvalidos, NoEncontrado

ESTADOS_CERRADOS = {"terminado", "rechazado"}


def _vigentes(objeto) -> Decimal:
    return objeto.horas_ajustadas if objeto.horas_ajustadas is not None else objeto.horas_sugeridas


def ajustar_horas(
    repo,
    calculo_id: int,
    motivo: str,
    detalles: dict[int, Decimal],
    total_horas: Decimal | None = None,
):
    """Ajusta horas por detalle (`{detalle_id: horas}`) y/o el total del cálculo."""
    calculo = repo.obtener_calculo(calculo_id)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado in ESTADOS_CERRADOS:
        raise Conflicto(f"No se pueden ajustar horas de un cálculo {calculo.estado}")
    estimacion = repo.estimacion_vigente(calculo_id)
    if estimacion is None:
        raise Conflicto("El cálculo todavía no tiene estimación")

    por_id = {d.id: d for d in estimacion.detalles}
    faltantes = sorted(set(detalles) - set(por_id))
    if faltantes:
        raise DatosInvalidos(f"Detalles que no son de la estimación vigente: {faltantes}")

    total_previo = estimacion.total_horas
    for detalle_id, horas in detalles.items():
        detalle = por_id[detalle_id]
        repo.registrar_ajuste(estimacion.id, detalle_id, _vigentes(detalle), horas, motivo)
        detalle.horas_ajustadas = horas
        detalle.motivo_ajuste = motivo
    if detalles:
        # total_horas guarda la suma del detalle con los ajustes (ver modelo Estimacion).
        estimacion.total_horas = sum((_vigentes(d) for d in estimacion.detalles), Decimal(0))

    if total_horas is not None:
        anterior = estimacion.horas_ajustadas
        repo.registrar_ajuste(
            estimacion.id,
            None,
            anterior if anterior is not None else total_previo,
            total_horas,
            motivo,
        )
        estimacion.horas_ajustadas = total_horas
        estimacion.motivo_ajuste = motivo

    repo.guardar()
    return estimacion
