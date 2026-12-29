"""Caso de uso de #14: aprobar un cálculo y dejar su última estimación original como definitiva."""

from dataclasses import dataclass

from app.application.errores import Conflicto, NoEncontrado

ESTADOS_QUE_SE_APRUEBAN = ("en_cotizacion", "aprobado")  # aprobar de nuevo reelige la definitiva


@dataclass(frozen=True)
class ResultadoAprobacion:
    calculo_id: int
    estado: str
    estimacion_id: int


def aprobar_calculo(calculo_id: int, aprobaciones) -> ResultadoAprobacion:
    """Pasa el cálculo a `aprobado`. `aprobaciones` da `obtener_calculo`, `originales` y `flush`."""
    calculo = aprobaciones.obtener_calculo(calculo_id)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado not in ESTADOS_QUE_SE_APRUEBAN:
        raise Conflicto(f"No se puede aprobar un cálculo en estado {calculo.estado}")
    originales = aprobaciones.originales(calculo.id)  # de la más vieja a la más nueva
    if not originales:
        raise Conflicto("El cálculo no tiene una estimación original para aprobar")

    definitiva = originales[-1]
    for estimacion in originales:
        estimacion.es_definitiva = False
    aprobaciones.flush()  # el índice único admite una sola definitiva: primero se apagan todas
    definitiva.es_definitiva = True
    calculo.estado = "aprobado"
    return ResultadoAprobacion(calculo.id, calculo.estado, definitiva.id)
