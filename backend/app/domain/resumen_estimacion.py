from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

NivelConfianza = Literal["alta", "media", "baja", "por_parametros"]

_NIVELES_IA_VALIDOS: set[str] = {"alta", "media", "baja"}
_NIVELES_VALIDOS: set[str] = {"alta", "media", "baja", "por_parametros"}


class ErrorResumenEstimacion(Exception):
    """Error de dominio al calcular o validar el resumen de una estimación."""


@dataclass(frozen=True)
class DetalleResumenEntrada:
    rol: str
    horas: Decimal
    horas_min: Decimal | None = None
    horas_max: Decimal | None = None
    uso_knn: bool = False
    confianza_ia: str | None = None


@dataclass(frozen=True)
class ResumenEstimacionCalculado:
    total_horas: Decimal
    horas_por_rol: dict[str, Decimal]
    horas_min: Decimal | None
    horas_max: Decimal | None
    confianza: NivelConfianza


def _normalizar_rol(rol: str) -> str:
    limpio = rol.strip().lower().replace("-", "_").replace(" ", "_")
    if limpio in {"oficial"}:
        return "oficial"
    if limpio in {"medio_oficial", "mediooficial"}:
        return "medio_oficial"
    if limpio in {"peon", "peón"}:
        return "peon"
    return limpio


_ORDEN_CONFIANZA = {"baja": 0, "media": 1, "alta": 2}
ROLES = ("oficial", "medio_oficial", "peon")


def _normalizar_confianza(
    valor: str | None,
    *,
    solo_ia: bool = False,
) -> NivelConfianza | None:
    if not valor:
        return None
    limpio = valor.strip().lower().replace(" ", "_")
    permitidos = _NIVELES_IA_VALIDOS if solo_ia else _NIVELES_VALIDOS
    if limpio in permitidos:
        return limpio  # type: ignore[return-value]
    return None


def calcular_resumen_estimacion(
    detalles: list[DetalleResumenEntrada],
    *,
    confianza_ia: str | None = None,
) -> ResumenEstimacionCalculado:
    """Resume los detalles. Confianza: sin k-NN `por_parametros`; todos con k-NN la más baja
    de sus confianzas (la calcula el módulo de IA); mezcla de ambos `baja`."""
    horas_por_rol: dict[str, Decimal] = {
        "oficial": Decimal("0.00"),
        "medio_oficial": Decimal("0.00"),
        "peon": Decimal("0.00"),
    }
    total = Decimal("0.00")

    suma_min = Decimal("0.00")
    suma_max = Decimal("0.00")
    rango_completo = len(detalles) > 0

    confianzas_knn: list[NivelConfianza] = []
    con_knn = 0

    for det in detalles:
        rol_norm = _normalizar_rol(det.rol)
        if rol_norm not in ROLES:
            raise ErrorResumenEstimacion(f"Rol desconocido en el detalle: '{det.rol}'")
        horas_por_rol[rol_norm] = (
            horas_por_rol.get(rol_norm, Decimal("0.00")) + det.horas
        ).quantize(Decimal("0.01"))
        total = (total + det.horas).quantize(Decimal("0.01"))

        if det.horas_min is None or det.horas_max is None:
            rango_completo = False
        else:
            suma_min = (suma_min + det.horas_min).quantize(Decimal("0.01"))
            suma_max = (suma_max + det.horas_max).quantize(Decimal("0.01"))

        if det.uso_knn:
            con_knn += 1
            nivel = _normalizar_confianza(det.confianza_ia, solo_ia=True)
            if nivel is not None:
                confianzas_knn.append(nivel)

    if rango_completo:
        horas_min: Decimal | None = suma_min
        horas_max: Decimal | None = suma_max
    else:
        horas_min = None
        horas_max = None

    if con_knn == 0:
        confianza: NivelConfianza = "por_parametros"
    elif con_knn < len(detalles):
        confianza = "baja"
    else:
        # `confianza_ia` (si llega) reemplaza a la de los detalles.
        nivel_ia = _normalizar_confianza(confianza_ia, solo_ia=True)
        candidatas = [nivel_ia] if nivel_ia else confianzas_knn
        if not candidatas:
            raise ErrorResumenEstimacion(
                "Se requiere una confianza IA válida ('alta', 'media' o 'baja') "
                "para estimaciones con k-NN."
            )
        confianza = min(candidatas, key=_ORDEN_CONFIANZA.__getitem__)

    return ResumenEstimacionCalculado(
        total_horas=total,
        horas_por_rol=horas_por_rol,
        horas_min=horas_min,
        horas_max=horas_max,
        confianza=confianza,
    )
