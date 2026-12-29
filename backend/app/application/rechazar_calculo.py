"""Rechazar un cálculo: el cliente no sigue. Queda en el historial, no se edita más."""

from app.application.errores import Conflicto, NoEncontrado

ESTADOS_QUE_SE_RECHAZAN = ("en_cotizacion", "aprobado")


def rechazar_calculo(calculo_id: int, calculos) -> str:
    """Pasa el cálculo a `rechazado`. `calculos` da `obtener_calculo` (con bloqueo)."""
    calculo = calculos.obtener_calculo(calculo_id)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado not in ESTADOS_QUE_SE_RECHAZAN:
        raise Conflicto(f"No se puede rechazar un cálculo en estado {calculo.estado}")
    calculo.estado = "rechazado"
    return calculo.estado
