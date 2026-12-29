"""Caso de uso: estimar las horas de un ítem con las reglas + margen.

La cantidad Q sale de lo que cuenta la regla (`se_cuenta_por`) y de los datos del ítem que
manda el backend. Si falta el dato, la tarea no se calcula y se informa en `sin_calcular`.

El rango mínimo–máximo es determinista: se calcula con la misma regla, por rol cuando la
regla trae el desglose, y con los factores de soldadura de la tabla `parametro`. El margen
y el k-NN no participan del rango.
"""

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from app.domain.estimacion import (
    ROLES,
    FactoresRango,
    Regla,
    es_por_calculo,
    es_tipologia_compleja,
    factor_peso_traslado,
    factores_rango_soldadura,
    horas_con_rango,
    horas_por_rol_con_rango,
    horas_sugeridas,
    sumar_por_rol,
)
from app.domain.reglas import (
    cantidad_contada,
    condiciones_evaluadas,
    estado_condicion,
    leer_condicion,
)


@dataclass(frozen=True)
class TareaCalculada:
    regla_id: int | None
    tarea: str | None
    se_cuenta_por: str | None
    cantidad: float
    horas: float
    explicacion: str
    horas_por_rol: dict[str, float]
    horas_min: float
    horas_max: float
    rango_min: float = 1.0
    rango_max: float = 1.0
    # Explicación estructurada: H = (T + Q·C)·F / 60, con T al rol `rol_preparacion`.
    tiempo_preparacion_min: float = 0.0  # T
    minutos_por_unidad: float = 0.0  # C (suma de los roles)
    factor_complejidad: float = 1.0  # F
    minutos_por_rol: dict[str, float] = field(default_factory=dict)
    rol_preparacion: str | None = None
    condicion: str | None = None
    condiciones: list[dict[str, Any]] = field(default_factory=list)


# `tipo` de lo que no se calculó. Los tres primeros dejan al ítem `parcial`; `sin_regla` no.
DATO_FALTANTE = "dato_faltante"
AMBIGUA = "ambigua"
CONDICION_INVALIDA = "condicion_invalida"
SIN_REGLA = "sin_regla"
# `tipo` de una regla que no aplica (no deja al ítem parcial).
CONDICION_NO_CUMPLE = "condicion_no_cumple"
INACTIVA = "inactiva"


@dataclass(frozen=True)
class TareaOmitida:
    regla_id: int | None
    tarea: str | None
    motivo: str
    tipo: str = DATO_FALTANTE
    condicion: str | None = None
    regla_ids: list[int] = field(default_factory=list)  # reglas en conflicto (ambigua)


@dataclass(frozen=True)
class Resultado:
    horas_por_tarea: list[float]
    horas_reglas: float
    horas_sugeridas: float
    detalle: list[TareaCalculada]
    sin_calcular: list[TareaOmitida]
    horas_min: float
    horas_max: float
    horas_por_rol: dict[str, float]  # por reglas, sin margen
    no_aplica: list[TareaOmitida] = field(default_factory=list)

    @property
    def parcial(self) -> bool:
        """Faltó un dato, hubo ambigüedad o una condición inválida. Sin regla o sin cumplir, no."""
        return any(o.tipo != SIN_REGLA for o in self.sin_calcular)


def multiplicador_tipologia(
    item: Mapping[str, Any] | None, leer_factor: Callable[[], float]
) -> float:
    """Multiplicador del ítem; el parámetro se lee solo si es de tipología compleja."""
    if item is None or not es_tipologia_compleja(
        item.get("tipo_trabajo"), item.get("caracteristicas") or {}
    ):
        return 1.0
    return leer_factor()


def estimar(
    tareas: list[tuple[Regla, float | None]],
    margen_error_pct: float,
    item: Mapping[str, Any] | None = None,
    distancia_km: float | None = None,
    parametros: Mapping[str, str] | None = None,
) -> Resultado:
    seleccionadas, omitidas, no_aplica = _seleccionar_reglas(tareas, item)
    calculadas: list[TareaCalculada] = []
    proceso = None if item is None else item.get("proceso_soldadura")

    for regla, cantidad in seleccionadas:
        q, motivo = _cantidad(regla, cantidad, item, distancia_km)
        if q is None:
            omitidas.append(TareaOmitida(regla.regla_id, regla.tarea, motivo, DATO_FALTANTE))
            continue
        if q < 0 or not math.isfinite(q):
            omitidas.append(
                TareaOmitida(regla.regla_id, regla.tarea, "la cantidad no es válida", DATO_FALTANTE)
            )
            continue

        factores = factores_rango_soldadura(regla.tarea, proceso, parametros)
        rangos = horas_por_rol_con_rango(regla, q, factores.minimo, factores.maximo)
        if rangos:
            horas_por_rol = {rol: rango.horas for rol, rango in rangos.items()}
            horas = sum(rango.horas for rango in rangos.values())
            minimo = sum(rango.minimo for rango in rangos.values())
            maximo = sum(rango.maximo for rango in rangos.values())
        else:
            # Sin desglose por rol (regla manual): el rango sale de la regla completa y
            # `horas_por_rol` queda vacío, sin inventar un rol.
            rango = horas_con_rango(regla, q, factores.minimo, factores.maximo)
            horas_por_rol = {}
            horas, minimo, maximo = rango.horas, rango.minimo, rango.maximo

        calculadas.append(
            TareaCalculada(
                regla_id=regla.regla_id,
                tarea=regla.tarea,
                se_cuenta_por=regla.se_cuenta_por,
                cantidad=q,
                horas=horas,
                explicacion=_explicar(regla, q, horas, minimo, maximo, factores),
                horas_por_rol=horas_por_rol,
                horas_min=minimo,
                horas_max=maximo,
                rango_min=factores.minimo,
                rango_max=factores.maximo,
                tiempo_preparacion_min=regla.tiempo_fijo_min,
                minutos_por_unidad=regla.minutos_por_unidad,
                factor_complejidad=regla.factor_complejidad,
                minutos_por_rol={
                    rol: m for rol in ROLES if (m := (regla.minutos_por_rol or {}).get(rol, 0)) > 0
                },
                rol_preparacion=(
                    next(iter(horas_por_rol), None) if regla.tiempo_fijo_min > 0 else None
                ),
                condicion=regla.condicion,
                condiciones=condiciones_evaluadas(leer_condicion(regla.condicion), item or {}),
            )
        )

    por_tarea = [t.horas for t in calculadas]
    reglas = sum(por_tarea)
    return Resultado(
        horas_por_tarea=por_tarea,
        horas_reglas=reglas,
        horas_sugeridas=horas_sugeridas(reglas, margen_error_pct),
        detalle=calculadas,
        sin_calcular=omitidas,
        horas_min=sum(t.horas_min for t in calculadas),
        horas_max=sum(t.horas_max for t in calculadas),
        horas_por_rol=sumar_por_rol(t.horas_por_rol for t in calculadas),
        no_aplica=no_aplica,
    )


def _seleccionar_reglas(
    tareas: list[tuple[Regla, float | None]],
    item: Mapping[str, Any] | None,
) -> tuple[list[tuple[Regla, float | None]], list[TareaOmitida], list[TareaOmitida]]:
    """Filtra por condición/activa y resuelve ambigüedades por tarea.

    Devuelve (seleccionadas, sin_calcular, no_aplica). `sin_calcular` deja el ítem parcial
    (dato faltante, ambigüedad, condición inválida); `no_aplica` son reglas inactivas o cuya
    condición no se cumple: ese trabajo puede no llevar la tarea.
    """
    omitidas: list[TareaOmitida] = []
    no_aplica: list[TareaOmitida] = []
    # Agrupa por tarea para detectar ambigüedad entre reglas de la misma tarea.
    grupos: dict[str, list[tuple[Regla, float | None, int]]] = {}
    orden: list[str] = []

    for regla, cantidad in tareas:
        if regla.activa is False:
            no_aplica.append(
                TareaOmitida(regla.regla_id, regla.tarea, "la regla está inactiva", INACTIVA)
            )
            continue

        try:
            partes = leer_condicion(regla.condicion)
        except ValueError as e:
            omitidas.append(
                TareaOmitida(
                    regla.regla_id,
                    regla.tarea,
                    f"condición inválida: {e}",
                    CONDICION_INVALIDA,
                    regla.condicion,
                )
            )
            continue

        estado, faltan = estado_condicion(partes, item or {})
        if estado == "no_cumple":
            no_aplica.append(
                TareaOmitida(
                    regla.regla_id,
                    regla.tarea,
                    "la condición de la regla no se cumple",
                    CONDICION_NO_CUMPLE,
                    regla.condicion,
                )
            )
            continue
        if estado == "faltan_datos":
            campos = ", ".join(f"'{c}'" for c in faltan)
            omitidas.append(
                TareaOmitida(
                    regla.regla_id,
                    regla.tarea,
                    f"falta el dato {campos} del ítem para evaluar la condición",
                    DATO_FALTANTE,
                    regla.condicion,
                )
            )
            continue

        clave = regla.tarea or f"__sin_tarea__{id(regla)}"
        if clave not in grupos:
            grupos[clave] = []
            orden.append(clave)
        grupos[clave].append((regla, cantidad, len(partes)))

    seleccionadas: list[tuple[Regla, float | None]] = []
    for clave in orden:
        candidatas = grupos[clave]
        max_partes = max(n for _, _, n in candidatas)
        mejores = [(r, c) for r, c, n in candidatas if n == max_partes]
        if len(mejores) > 1:
            # Empate en especificidad: no se elige ninguna, se informa.
            tarea = mejores[0][0].tarea
            ids = [r.regla_id for r, _ in mejores if r.regla_id is not None]
            omitidas.append(
                TareaOmitida(
                    None,
                    tarea,
                    "ambigüedad: más de una regla aplica a la misma tarea "
                    f"con la misma especificidad (reglas {', '.join(map(str, ids))})",
                    AMBIGUA,
                    regla_ids=ids,
                )
            )
            continue
        seleccionadas.append(mejores[0])

    # Una tarea cuyas reglas no aplican ninguna (y sin otro problema) se informa como sin regla.
    con_resultado = set(grupos) | {o.tarea for o in omitidas}
    for tarea in dict.fromkeys(o.tarea for o in no_aplica if o.tarea):
        if tarea not in con_resultado:
            omitidas.append(
                TareaOmitida(None, tarea, "ninguna regla de la tarea aplica a este ítem", SIN_REGLA)
            )
    return seleccionadas, omitidas, no_aplica


def _cantidad(
    regla: Regla,
    cantidad: float | None,
    item: Mapping[str, Any] | None,
    distancia_km: float | None,
) -> tuple[float | None, str]:
    if regla.se_cuenta_por:
        if item is None:
            if cantidad is not None:
                # Compatibilidad: un cliente viejo puede mandar la cantidad ya contada.
                return cantidad, ""
            return None, f"no se envió el ítem para contar '{regla.se_cuenta_por}'"
        q = cantidad_contada(item, regla.se_cuenta_por, distancia_km)
        if q is None:
            return None, f"falta el dato '{regla.se_cuenta_por}' del ítem"
        return q, ""
    if cantidad is None:
        return None, "falta la cantidad a contar"
    return cantidad, ""


def _explicar(
    regla: Regla,
    cantidad: float,
    horas: float,
    minimo: float,
    maximo: float,
    factores: FactoresRango,
) -> str:
    nombre = regla.tarea or "regla"
    cuenta = regla.se_cuenta_por or "cantidad"
    central = (
        f"{nombre}: {cantidad:g} {cuenta} → "
        f"({regla.tiempo_fijo_min:g} + {cantidad:g}×{regla.minutos_por_unidad:g})"
        f"×{regla.factor_complejidad:g}/60 = {horas:.2f} h"
    )
    if not factores.aplica:
        return f"{central} | rango: mínimo = máximo (sin factor de rango en esta tarea)"

    detalle = (
        f"rango ({factores.clave_min}={factores.minimo:g}, "
        f"{factores.clave_max}={factores.maximo:g}; solo varía C de soldadura): "
        f"{minimo:.2f}–{maximo:.2f} h"
    )
    return f"{central} | {detalle}"


@dataclass(frozen=True)
class ItemAEstimar:
    id: int | str
    item: Mapping[str, Any]
    tareas: list[tuple[Regla, float | None]]


@dataclass(frozen=True)
class Reparto:
    """Parte del traslado del cálculo que le toca a un ítem (sin margen)."""

    horas: float = 0.0
    horas_por_rol: dict[str, float] = field(default_factory=dict)
    horas_min: float = 0.0
    horas_max: float = 0.0


@dataclass(frozen=True)
class ResultadoItem:
    id: int | str
    parcial: bool
    resultado: Resultado  # solo las tareas propias del ítem
    traslado_asignado: Reparto


@dataclass(frozen=True)
class ResultadoCalculo:
    items: list[ResultadoItem]
    calculo: Resultado  # tareas por cálculo (traslado), contadas una sola vez
    horas_reglas: float
    horas_por_rol: dict[str, float]
    horas_min: float
    horas_max: float
    parcial: bool


def estimar_calculo(
    items: list[ItemAEstimar],
    distancia_km: float | None = None,
    parametros: Mapping[str, str] | None = None,
) -> ResultadoCalculo:
    """Estima todos los ítems de un cálculo. Sin margen; cada ítem es independiente.

    Las tareas por cálculo (traslado) no se calculan por ítem: se calculan una vez y sus
    horas se reparten en partes iguales entre los ítems con `lleva_colocacion` a los que
    la regla aplica. Si existe el parámetro `traslado_factor_peso_por_tonelada`, F del traslado
    se multiplica por `1 + factor × peso_total_t` (suma de `peso_kg` de esos ítems / 1000).
    Los totales usan el bloque `calculo`, no los repartos (no se duplica).
    """
    propios = [
        estimar([t for t in it.tareas if not es_por_calculo(t[0])], 0.0, it.item, distancia_km,
                parametros)
        for it in items
    ]  # fmt: skip
    omitidas_item: list[list[TareaOmitida]] = [[] for _ in items]
    no_aplica_item: list[list[TareaOmitida]] = [[] for _ in items]
    reglas: dict[tuple, tuple[Regla, float | None, list[int]]] = {}
    hay_traslado = False
    for pos, it in enumerate(items):
        por_calculo = [t for t in it.tareas if es_por_calculo(t[0])]
        hay_traslado = hay_traslado or bool(por_calculo)
        if not por_calculo or it.item.get("lleva_colocacion") is not True:
            continue
        seleccion, omitidas, no_aplica = _seleccionar_reglas(por_calculo, it.item)
        omitidas_item[pos].extend(omitidas)
        no_aplica_item[pos].extend(no_aplica)
        for regla, cantidad in seleccion:
            clave = (
                regla.regla_id,
                regla.tarea,
                regla.se_cuenta_por,
                regla.tiempo_fijo_min,
                regla.minutos_por_unidad,
                regla.factor_complejidad,
                cantidad,
            )
            reglas.setdefault(clave, (regla, cantidad, []))[2].append(pos)

    repartos = [Reparto() for _ in items]
    calculo = Resultado([], 0.0, 0.0, [], [], 0.0, 0.0, {})
    for regla, cantidad, posiciones in reglas.values():
        # ponytail: la cantidad se cuenta con el primer ítem; para `km` no importa cuál es.
        # Recargo por peso: F × (1 + factor × t) con el peso de los ítems que reciben el traslado.
        peso_kg = sum(float(items[p].item.get("peso_kg") or 0) for p in posiciones)
        regla = replace(
            regla,
            factor_complejidad=regla.factor_complejidad * factor_peso_traslado(parametros, peso_kg),
        )
        r = estimar([(regla, cantidad)], 0.0, items[posiciones[0]].item, distancia_km, parametros)
        calculo = _unir(calculo, r)
        for pos in posiciones:
            omitidas_item[pos].extend(r.sin_calcular)
            repartos[pos] = _sumar_reparto(repartos[pos], r, len(posiciones))
    if hay_traslado and not reglas:
        calculo.sin_calcular.append(
            TareaOmitida(
                None,
                "traslado",
                "ningún ítem con lleva_colocacion recibe el traslado",
                DATO_FALTANTE,
            )
        )

    resultados = [
        ResultadoItem(
            id=it.id,
            parcial=propios[i].parcial or any(o.tipo != SIN_REGLA for o in omitidas_item[i]),
            resultado=_con_omitidas(propios[i], omitidas_item[i], no_aplica_item[i]),
            traslado_asignado=repartos[i],
        )
        for i, it in enumerate(items)
    ]
    todos = [*propios, calculo]
    return ResultadoCalculo(
        items=resultados,
        calculo=calculo,
        horas_reglas=sum(r.horas_reglas for r in todos),
        horas_por_rol=sumar_por_rol(r.horas_por_rol for r in todos),
        horas_min=sum(r.horas_min for r in todos),
        horas_max=sum(r.horas_max for r in todos),
        parcial=any(r.parcial for r in resultados) or calculo.parcial,
    )


def _unir(a: Resultado, b: Resultado) -> Resultado:
    return Resultado(
        horas_por_tarea=[*a.horas_por_tarea, *b.horas_por_tarea],
        horas_reglas=a.horas_reglas + b.horas_reglas,
        horas_sugeridas=0.0,
        detalle=[*a.detalle, *b.detalle],
        sin_calcular=[*a.sin_calcular, *b.sin_calcular],
        horas_min=a.horas_min + b.horas_min,
        horas_max=a.horas_max + b.horas_max,
        horas_por_rol=sumar_por_rol([a.horas_por_rol, b.horas_por_rol]),
        no_aplica=[*a.no_aplica, *b.no_aplica],
    )


def _con_omitidas(
    r: Resultado, extra: list[TareaOmitida], no_aplica: list[TareaOmitida]
) -> Resultado:
    return Resultado(
        **{
            **r.__dict__,
            "sin_calcular": [*r.sin_calcular, *extra],
            "no_aplica": [*r.no_aplica, *no_aplica],
        }
    )


def _sumar_reparto(a: Reparto, r: Resultado, n: int) -> Reparto:
    return Reparto(
        horas=a.horas + r.horas_reglas / n,
        horas_por_rol=sumar_por_rol(
            [a.horas_por_rol, {rol: h / n for rol, h in r.horas_por_rol.items()}]
        ),
        horas_min=a.horas_min + r.horas_min / n,
        horas_max=a.horas_max + r.horas_max / n,
    )
