from decimal import Decimal
from typing import Protocol

from app.application.errores import Conflicto
from app.domain.resumen_estimacion import (
    DetalleResumenEntrada,
    NivelConfianza,
    calcular_resumen_estimacion,
)

ESTADOS_CERRADOS = {"terminado", "rechazado"}


class EstimacionNoEncontradaError(Exception):
    """Se lanza cuando no existe la estimación solicitada."""


class RepositorioResumenEstimacion(Protocol):
    def obtener_por_id(self, estimacion_id: int) -> dict[str, object] | None: ...

    def obtener_detalles_estimacion(self, estimacion_id: int) -> list[DetalleResumenEntrada]: ...

    def persistir_resumen_estimacion(
        self,
        *,
        estimacion_id: int,
        total_horas: Decimal,
        horas_min: Decimal | None,
        horas_max: Decimal | None,
        confianza: NivelConfianza,
    ) -> None: ...


class ResumenEstimacionSalida:
    def __init__(
        self,
        *,
        estimacion_id: int,
        calculo_id: int | None = None,
        metodo: str | None = None,
        total_horas: Decimal,
        horas_por_rol: dict[str, Decimal],
        horas_min: Decimal | None,
        horas_max: Decimal | None,
        confianza: NivelConfianza,
    ) -> None:
        self.estimacion_id = estimacion_id
        self.calculo_id = calculo_id
        self.metodo = metodo
        self.total_horas = total_horas
        self.horas_por_rol = horas_por_rol
        self.horas_min = horas_min
        self.horas_max = horas_max
        self.confianza = confianza


def generar_y_guardar_resumen_estimacion(
    repo: RepositorioResumenEstimacion,
    *,
    estimacion_id: int,
    confianza_ia: str | None = None,
) -> ResumenEstimacionSalida:
    estimacion = repo.obtener_por_id(estimacion_id)
    if estimacion is None:
        raise EstimacionNoEncontradaError(f"No existe la estimación con id={estimacion_id}")
    if estimacion.get("calculo_estado") in ESTADOS_CERRADOS:
        raise Conflicto(
            f"No se puede modificar una estimación de un cálculo {estimacion['calculo_estado']}"
        )

    metodo_raw = estimacion.get("metodo")
    metodo = metodo_raw if isinstance(metodo_raw, str) else "reglas"

    detalles = repo.obtener_detalles_estimacion(estimacion_id)
    calculado = calcular_resumen_estimacion(detalles, confianza_ia=confianza_ia)

    repo.persistir_resumen_estimacion(
        estimacion_id=estimacion_id,
        total_horas=calculado.total_horas,
        horas_min=calculado.horas_min,
        horas_max=calculado.horas_max,
        confianza=calculado.confianza,
    )

    calculo_id_raw = estimacion.get("calculo_id")

    return ResumenEstimacionSalida(
        estimacion_id=estimacion_id,
        calculo_id=calculo_id_raw if isinstance(calculo_id_raw, int) else None,
        metodo=metodo,
        total_horas=calculado.total_horas,
        horas_por_rol=calculado.horas_por_rol,
        horas_min=calculado.horas_min,
        horas_max=calculado.horas_max,
        confianza=calculado.confianza,
    )


def calcular_y_guardar_resumen_version(
    repo: RepositorioResumenEstimacion,
    *,
    estimacion_id: int,
    confianza_ia: str | None = None,
) -> ResumenEstimacionSalida:
    return generar_y_guardar_resumen_estimacion(
        repo, estimacion_id=estimacion_id, confianza_ia=confianza_ia
    )
