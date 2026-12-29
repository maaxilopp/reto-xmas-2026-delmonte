from dataclasses import dataclass
from decimal import Decimal

from app.application.errores import Conflicto, NoEncontrado
from app.domain.desvios import Desvio, calcular_desvio

ESTADOS_CERRADOS = ("terminado", "rechazado")


@dataclass(frozen=True)
class DesvioRol:
    rol_id: int | None  # None: horas reales anotadas sin rol
    desvio: Desvio


@dataclass(frozen=True)
class DesvioItem:
    item_id: int
    nro_item: int
    nombre: str
    desvio: Desvio
    por_rol: list[DesvioRol]


@dataclass(frozen=True)
class ResultadoCierre:
    calculo_id: int
    estado: str
    estimacion_id: int
    total: Desvio
    items: list[DesvioItem]


def _suma(valores) -> Decimal:
    return sum(valores, Decimal(0))


def finalizar_calculo(calculo_id: int, cierre) -> ResultadoCierre:

    calculo = cierre.obtener_calculo(calculo_id)
    if calculo is None:
        raise NoEncontrado("El cálculo no existe")
    if calculo.estado in ESTADOS_CERRADOS:
        raise Conflicto(f"No se puede finalizar un cálculo en estado {calculo.estado}")
    if not any(item.registros_horas for item in calculo.items):
        raise Conflicto("El cálculo no tiene horas reales registradas")

    # La original definitiva o, si todavía no se eligió, la última original (nunca la retroactiva).
    estimacion = cierre.estimacion_original(calculo.id)
    if estimacion is None:
        raise Conflicto("El cálculo no tiene una estimación original para comparar")

    # Horas estimadas por (ítem, rol): las ajustadas a mano si hay, si no las sugeridas.
    estimadas: dict[tuple[int, int | None], Decimal] = {}
    for d in estimacion.detalles:
        horas = d.horas_sugeridas if d.horas_ajustadas is None else d.horas_ajustadas
        clave = (d.item_id, d.rol_id)
        estimadas[clave] = estimadas.get(clave, Decimal(0)) + horas

    # Horas reales por (ítem, rol).
    reales: dict[tuple[int, int | None], Decimal] = {}
    for item in calculo.items:
        for registro in item.registros_horas:
            clave = (item.id, registro.rol_id)
            reales[clave] = reales.get(clave, Decimal(0)) + registro.horas

    items = []
    for item in sorted(calculo.items, key=lambda i: (i.nro_item, i.id)):
        roles = {rol for (item_id, rol) in (*estimadas, *reales) if item_id == item.id}
        por_rol = [
            DesvioRol(
                rol,
                calcular_desvio(
                    estimadas.get((item.id, rol), Decimal(0)),
                    reales.get((item.id, rol), Decimal(0)),
                ),
            )
            for rol in sorted(roles, key=lambda r: (r is None, r or 0))  # "sin rol" al final
        ]
        desvio_item = calcular_desvio(
            _suma(r.desvio.horas_estimadas for r in por_rol),
            _suma(r.desvio.horas_reales for r in por_rol),
        )
        items.append(DesvioItem(item.id, item.nro_item, item.nombre, desvio_item, por_rol))

    # El total estimado es el del cálculo (con el ajuste manual si lo hubo), como en el listado.
    total_estimado = (
        estimacion.total_horas if estimacion.horas_ajustadas is None else estimacion.horas_ajustadas
    )
    total = calcular_desvio(total_estimado, _suma(reales.values()))

    calculo.estado = "terminado"
    return ResultadoCierre(calculo.id, calculo.estado, estimacion.id, total, items)
