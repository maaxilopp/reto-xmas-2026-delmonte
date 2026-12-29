"""Pasar un cálculo aprobado a `en_curso`: la obra empieza."""

from app.application.errores import Conflicto, NoEncontrado


def iniciar_calculo(calculo_id: int, calculos) -> str:
    """Pasa `aprobado` -> `en_curso`. `calculos` da `obtener_calculo` (con bloqueo)."""
    calculo = calculos.obtener_calculo(calculo_id)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado != "aprobado":
        raise Conflicto(
            f"Solo se puede iniciar un cálculo aprobado; está en estado {calculo.estado}"
        )
    calculo.estado = "en_curso"
    return calculo.estado
