from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal

import httpx

from app.application.estimar_calculo import DetalleCalculado, datos_del_item
from app.domain.valores import COMPLEJIDAD

MINIMO_COMPARABLES = 3  # lo controla la IA; acá solo sirve para armar el aviso
CONFIANZAS_IA = ("alta", "media", "baja")
_DOS_DECIMALES = Decimal("0.01")


class ModuloIaCaido(Exception):
    """La IA no está configurada, no respondió o contestó algo inválido."""


@dataclass(frozen=True)
class Comparable:
    """Un ítem de una obra terminada con el que se compara."""

    item: object
    calculo_id: int
    horas_reales: Decimal
    horas_reglas: Decimal | None  # de la estimación retroactiva; None si la obra no tiene
    # nombre de la tarea -> (horas reales, horas por reglas). Solo las tareas con ambas > 0.
    por_tarea: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    es_medido: bool = True  # False si alguna hora del ítem es una estimación a posteriori


@dataclass(frozen=True)
class ReferenciaCalculada:
    item_id: int
    item_historico_id: int
    posicion: int
    similitud: Decimal
    ratio: Decimal


@dataclass(frozen=True)
class ResultadoKnn:
    detalles: list[tuple[int, DetalleCalculado]]
    referencias: list[ReferenciaCalculada]
    avisos: list[str]
    version_modelo: str | None
    confianza_por_item: dict[int, str]  # solo los ítems donde se usó k-NN


def _dos(valor) -> Decimal:
    return Decimal(str(valor)).quantize(_DOS_DECIMALES)


def _historial_de(tipo_trabajo_id, calculo_id, historial, pedir_retroactiva) -> list[Comparable]:
    """Los comparables con horas por reglas. Si a una obra le falta la retroactiva, se pide."""
    comparables = historial.comparables(tipo_trabajo_id, calculo_id)
    faltan = {c.calculo_id for c in comparables if c.horas_reglas is None}
    if faltan:
        for id_obra in sorted(faltan):
            pedir_retroactiva(id_obra)
        comparables = historial.comparables(tipo_trabajo_id, calculo_id)
    return [c for c in comparables if c.horas_reglas and c.horas_reglas > 0 and c.horas_reales > 0]


def _datos_para_ia(item, nombre_tipo: str) -> dict:
    datos = datos_del_item(item, nombre_tipo)
    if datos.get("complejidad") in COMPLEJIDAD:
        datos["complejidad"] = COMPLEJIDAD.index(datos["complejidad"]) + 1
    return datos


def _entrada_historial(c: Comparable, nombre_tipo: str) -> dict:
    entrada = {
        "item": _datos_para_ia(c.item, nombre_tipo),
        "horas_reales": float(c.horas_reales),
        "horas_reglas": float(c.horas_reglas),
        "registro_completo": bool(getattr(c.item, "registro_completo", True)),
        "es_medido": c.es_medido,
    }
    if c.por_tarea:
        entrada["por_tarea"] = {
            t: {"horas_reales": float(r), "horas_reglas": float(g)}
            for t, (r, g) in c.por_tarea.items()
        }
    return entrada


def _pedir_factor(ia, payload: dict) -> dict:
    if ia is None:
        raise ModuloIaCaido("MODULO_IA_URL no está configurada")
    try:
        respuesta = ia(payload)
        usa_knn = bool(respuesta["usa_knn"])
        if usa_knn and Decimal(str(respuesta["factor_analogia"])) <= 0:
            raise ValueError("factor_analogia no positivo")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, ArithmeticError) as e:
        raise ModuloIaCaido(str(e)) from e
    return respuesta


def _referencias(respuesta: dict, item_id: int, ids_historicos: set[int]):
    """Los vecinos que devolvió la IA. Se descartan los que no estaban en el pedido."""
    return [
        ReferenciaCalculada(
            item_id,
            r["item_historico_id"],
            r["posicion"],
            Decimal(str(r["similitud"])),
            Decimal(str(r["ratio"])),
        )
        for r in respuesta.get("referencias", [])
        if r["item_historico_id"] in ids_historicos
    ]


def _con_factor(d, respuesta: dict, tarea: str | None, margen_pct: Decimal):
    """La fila con el factor de su tarea (si la IA lo dio) o el general, y el rango de la IA."""
    propio = (respuesta.get("factores_por_tarea") or {}).get(tarea) or respuesta
    factor = Decimal(str(propio["factor_analogia"]))
    minimo, maximo = propio.get("factor_min"), propio.get("factor_max")
    if minimo is not None and maximo is not None:
        # El rango sale de los factores de la IA, con el mismo margen que las horas sugeridas.
        con_margen = d.horas_reglas * (1 + margen_pct / 100)
        horas_min = _dos(con_margen * Decimal(str(minimo)))
        horas_max = _dos(con_margen * Decimal(str(maximo)))
    else:  # ponytail: sin factor_min/max se escala el rango de las reglas, como antes
        horas_min = _dos(d.horas_min * factor) if d.horas_min is not None else None
        horas_max = _dos(d.horas_max * factor) if d.horas_max is not None else None
    # El margen va DESPUÉS del factor: horas por reglas (sin margen) × factor × margen.
    return replace(
        d,
        factor_analogia=factor,
        metodo="reglas_knn",
        horas_sugeridas=_dos(d.horas_reglas * factor * (1 + margen_pct / 100)),
        horas_min=horas_min,
        horas_max=horas_max,
    )


def aplicar_knn(
    calculo,
    detalles: list[tuple[int, DetalleCalculado]],
    margen_pct: Decimal,
    tipos: dict[int, str],
    *,
    ia: Callable[[dict], dict] | None,
    historial,
    pedir_retroactiva: Callable[[int], object],
    nombres_tarea: dict[int, str] | None = None,
) -> ResultadoKnn:
    """Ajusta con k-NN los detalles de cada ítem. `ia(payload)` es la llamada al módulo de IA."""
    ajustados: dict[int, dict] = {}  # ítem -> respuesta de la IA (factor general y por tarea)
    nombres_tarea = nombres_tarea or {}
    referencias: list[ReferenciaCalculada] = []
    avisos: list[str] = []
    confianza_por_item: dict[int, str] = {}
    versiones: list[str] = []
    con_detalle = {item_id for item_id, _ in detalles}
    por_tipo: dict[int, list[Comparable]] = {}

    for item in calculo.items:
        if item.id not in con_detalle:
            continue
        nombre_tipo = tipos.get(item.tipo_trabajo_id, "")
        if item.tipo_trabajo_id not in por_tipo:
            por_tipo[item.tipo_trabajo_id] = _historial_de(
                item.tipo_trabajo_id, calculo.id, historial, pedir_retroactiva
            )
        comparables = por_tipo[item.tipo_trabajo_id]
        pedido = {
            "item": _datos_para_ia(item, nombre_tipo),
            "historial": [_entrada_historial(c, nombre_tipo) for c in comparables],
        }
        donde = f"Ítem {item.nro_item}"
        try:
            respuesta = _pedir_factor(ia, pedido)
        except ModuloIaCaido:
            avisos.append(f"{donde}: No se usó k-NN: el módulo de IA no respondió")
            continue
        if not respuesta["usa_knn"]:
            n = respuesta.get("comparables", len(comparables))
            trabajos = "trabajo" if n == 1 else "trabajos"
            avisos.append(
                f"{donde}: No se usó k-NN: hay {n} {trabajos} de tipo {nombre_tipo} para comparar "
                f"y se necesitan {MINIMO_COMPARABLES}."
            )
            continue
        ajustados[item.id] = respuesta
        confianza = str(respuesta.get("confianza", "")).lower()
        confianza_por_item[item.id] = confianza if confianza in CONFIANZAS_IA else "baja"
        if respuesta.get("version_modelo"):
            versiones.append(respuesta["version_modelo"])
        referencias.extend(_referencias(respuesta, item.id, {c.item.id for c in comparables}))

    nuevos = []
    for item_id, d in detalles:
        respuesta = ajustados.get(item_id)
        if respuesta is not None:
            d = _con_factor(d, respuesta, nombres_tarea.get(d.tarea_id), margen_pct)
        nuevos.append((item_id, d))
    return ResultadoKnn(
        nuevos, referencias, avisos, versiones[0] if versiones else None, confianza_por_item
    )
