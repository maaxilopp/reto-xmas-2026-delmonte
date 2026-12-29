"""Core IA (k-NN) de la estimación de horas de Herrería Del Monte.

Qué hace
--------
Corrige las horas que dan las reglas de tiempo mirando cómo les fue a esas reglas
en ítems parecidos ya terminados. Devuelve un *factor de analogía* (por ejemplo
1,15 = "en obras parecidas las reglas se quedaron un 15 % cortas") y el backend
multiplica las horas de las reglas por ese factor.

Diseño
------
* Es una función pura: recibe todo en los argumentos y no lee ninguna base.
* No depende de librerías externas (solo la biblioteca estándar).
* Un ítem = una unidad de análisis. Las horas son horas-persona.
* Dos niveles de corrección:
    - factor del ÍTEM: con el total de horas de cada vecino (sirve con obras viejas
      que solo anotaron el total);
    - factor por TAREA: con las horas de esa tarea, solo si hay al menos 3 vecinos que
      la registraron. Así una regla que acierta (ej. corte) no se toca porque otra
      (ej. soldadura) se quedó corta.
  El backend usa el factor de la tarea cuando existe y el del ítem cuando no.

Uso mínimo
----------
    from app.domain.knn import estimar_factor
    resultado = estimar_factor(item, historial)

`item` es un dict con los campos de ITEM (incluido el JSON `caracteristicas`).
`historial` es una lista de dicts:
    {"item": {...}, "horas_reales": 31.5, "horas_reglas": 26.0,
     "registro_completo": True, "es_medido": True,      # opcionales, por defecto True
     "por_tarea": {                                     # opcional
         "armado_soldadura": {"horas_reales": 12.0, "horas_reglas": 9.5},
         "pintura": {"horas_reales": 4.0, "horas_reglas": 4.2}}}

IMPORTANTE: `horas_reglas` del historial tiene que ser el cálculo RETROACTIVO, hecho
con la versión de reglas vigente, y no la estimación original de aquella época.
Si no, el ratio mide un sistema de reglas que ya no existe.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from statistics import mean, median
from typing import Any

VERSION_MODELO = "knn-1.1.0"

# Peso de cada variable en la distancia. Son valores iniciales de partida: se afinan
# midiendo el error con datos reales (ver evaluar.py). Una variable que no figura acá
# no participa de la distancia, salvo las claves de `caracteristicas`, que usan
# `peso_por_defecto`.
PESOS_POR_DEFECTO: dict[str, float] = {
    # medidas y cantidad
    "cantidad": 1.0,
    "ancho_m": 1.5,
    "alto_m": 1.5,
    # lo que más mueve las horas de taller
    "peso_kg": 2.0,
    "uniones": 2.0,
    "metros_soldadura": 2.0,
    "n_cortes": 1.0,
    "complejidad": 1.5,
    # derivados del metraje (correlacionados con el peso, por eso pesan poco)
    "superficie_m2": 1.0,
    "metros_perfil": 0.5,
    "cantidad_barras": 0.5,
    "m2_chapa": 0.5,
    "cant_herrajes": 1.0,
    # proceso y terminación
    "proceso_soldadura": 1.0,
    "tipo_cordon": 1.0,
    "terminacion": 1.0,
    "tercerizado": 1.0,
    # colocación
    "lleva_colocacion": 1.5,
    "altura_colocacion_m": 0.5,
    "anclajes": 0.5,
}

# Variables ordinales con escala fija: distancia = |a - b| / rango.
RANGOS_ORDINALES: dict[str, float] = {"complejidad": 2.0}  # escala 1 a 3


@dataclass(frozen=True)
class Config:
    k: int = 3  # vecinos que se usan
    min_comparables: int = 3  # con menos que esto no se corrige (factor 1)
    tope_inferior: float = 0.5  # el factor nunca baja de esto
    tope_superior: float = 2.0  # ni sube de esto
    min_cobertura: float = 0.5  # fracción mínima del peso de variables compartidas
    distancia_maxima: float | None = None  # None = no se descarta por lejanía
    pesos: Mapping[str, float] = field(default_factory=lambda: dict(PESOS_POR_DEFECTO))
    peso_por_defecto: float = 1.0  # para las claves de `caracteristicas`
    # umbrales de confianza
    alta_comparables: int = 5
    alta_similitud: float = 0.75
    alta_dispersion: float = 0.20
    media_similitud: float = 0.60
    media_dispersion: float = 0.50


# --------------------------------------------------------------------------- #
# Distancia entre dos ítems (tipo Gower: sirve con variables mixtas y faltantes)
# --------------------------------------------------------------------------- #
def _variables(item: Mapping[str, Any], cfg: Config) -> dict[str, Any]:
    """Variables con valor de un ítem, con `caracteristicas` aplanado."""
    out: dict[str, Any] = {}
    for nombre in cfg.pesos:
        valor = item.get(nombre)
        if valor is not None:
            out[nombre] = valor
    for clave, valor in (item.get("caracteristicas") or {}).items():
        if valor is not None:
            out[f"caracteristicas.{clave}"] = valor
    return out


def _peso(nombre: str, cfg: Config) -> float:
    return cfg.pesos.get(nombre, cfg.peso_por_defecto)


def _dist_variable(nombre: str, a: Any, b: Any) -> float:
    """Distancia entre dos valores de una variable, siempre entre 0 y 1."""
    if isinstance(a, (list, tuple, set)) or isinstance(b, (list, tuple, set)):
        # lista de opciones (ej. tercerizado = ["corte_perforado", "plegado"]):
        # 1 - (en común / en total). Dos listas vacías son iguales.
        sa = set(a) if isinstance(a, (list, tuple, set)) else {a}
        sb = set(b) if isinstance(b, (list, tuple, set)) else {b}
        union = sa | sb
        return 0.0 if not union else 1.0 - len(sa & sb) / len(union)
    if isinstance(a, (bool, str)) or isinstance(b, (bool, str)):
        return 0.0 if a == b else 1.0  # categórica: igual o distinta
    a, b = float(a), float(b)
    rango = RANGOS_ORDINALES.get(nombre)
    if rango:
        return min(abs(a - b) / rango, 1.0)  # ordinal con escala fija
    mayor = max(abs(a), abs(b))
    return 0.0 if mayor == 0 else abs(a - b) / mayor  # numérica: diferencia relativa


def distancia(
    item_a: Mapping[str, Any], item_b: Mapping[str, Any], cfg: Config
) -> tuple[float, float] | None:
    """Devuelve (distancia entre 0 y 1, cobertura) o None si no hay nada en común.

    Solo se comparan las variables que tienen valor en AMBOS ítems. La cobertura es
    qué fracción del peso de las variables de `item_a` pudo compararse.
    """
    va, vb = _variables(item_a, cfg), _variables(item_b, cfg)
    comunes = [n for n in va if n in vb]
    peso_total = sum(_peso(n, cfg) for n in va)
    peso_comun = sum(_peso(n, cfg) for n in comunes)
    if peso_total == 0 or peso_comun == 0:
        return None
    suma = sum(_peso(n, cfg) * _dist_variable(n, va[n], vb[n]) for n in comunes)
    return suma / peso_comun, peso_comun / peso_total


# --------------------------------------------------------------------------- #
# Algoritmo principal
# --------------------------------------------------------------------------- #
def _horas_validas(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


def _puede_compararse(entrada: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    """¿Este ítem del historial puede ser vecino del ítem a estimar? (por ítem o por tarea)"""
    hist = entrada.get("item")
    if not isinstance(hist, Mapping):
        return False
    if hist.get("tipo_trabajo") != item.get("tipo_trabajo"):
        return False  # solo el mismo tipo de trabajo
    if hist.get("id") is not None and hist.get("id") == item.get("id"):
        return False  # un ítem no es vecino de sí mismo
    return entrada.get("es_medido", True) is not False  # horas medidas, no reconstruidas


def _sirve_para_el_item(entrada: Mapping[str, Any]) -> bool:
    """Para el factor del ítem hacen falta los totales y que estén todas las etapas."""
    if not entrada.get("registro_completo", True):
        return False  # obra con etapas sin registrar: su total está corto
    return _horas_validas(entrada.get("horas_reales")) and _horas_validas(
        entrada.get("horas_reglas")
    )


def _horas_de_tarea(entrada: Mapping[str, Any], tarea: str) -> tuple[float, float] | None:
    """(reales, reglas) de una tarea, si el vecino la registró. Una tarea registrada sirve
    aunque a la obra le falten otras etapas, por eso acá no se mira registro_completo."""
    datos = (entrada.get("por_tarea") or {}).get(tarea)
    if not isinstance(datos, Mapping):
        return None
    reales, reglas = datos.get("horas_reales"), datos.get("horas_reglas")
    if _horas_validas(reales) and _horas_validas(reglas):
        return reales, reglas
    return None


def _acotar(x: float, cfg: Config) -> float:
    return max(cfg.tope_inferior, min(cfg.tope_superior, x))


def _confianza(comparables: int, similitud_media: float, dispersion: float, cfg: Config) -> str:
    if (
        comparables >= cfg.alta_comparables
        and similitud_media >= cfg.alta_similitud
        and dispersion <= cfg.alta_dispersion
    ):
        return "alta"
    if similitud_media >= cfg.media_similitud and dispersion <= cfg.media_dispersion:
        return "media"
    return "baja"


# Candidato = (distancia, id para desempatar, entrada del historial, ratio reales ÷ reglas)
Candidato = tuple[float, str, Mapping[str, Any], float]


def _factor(candidatos: list[Candidato], cfg: Config) -> dict[str, Any]:
    """Toma los k más cercanos y calcula factor, rango, confianza y referencias."""
    candidatos = sorted(candidatos, key=lambda c: (c[0], c[1]))  # desempate por id
    vecinos = candidatos[: cfg.k]
    ratios = [r for _, _, _, r in vecinos]
    factor = _acotar(median(ratios), cfg)
    factor_min, factor_max = _acotar(min(ratios), cfg), _acotar(max(ratios), cfg)
    similitudes = [1.0 - d for d, _, _, _ in vecinos]
    dispersion = (factor_max - factor_min) / factor
    return {
        "factor_analogia": round(factor, 4),
        "factor_min": round(factor_min, 4),
        "factor_max": round(factor_max, 4),
        "confianza": _confianza(len(candidatos), mean(similitudes), dispersion, cfg),
        "comparables": len(candidatos),
        "referencias": [
            {
                "item_historico_id": e["item"].get("id"),
                "posicion": pos,
                "similitud": round(sim, 4),
                "ratio": round(r, 4),
            }
            for pos, ((_, _, e, r), sim) in enumerate(zip(vecinos, similitudes, strict=True), 1)
        ],
    }


def estimar_factor(
    item: Mapping[str, Any], historial: Sequence[Mapping[str, Any]], cfg: Config | None = None
) -> dict[str, Any]:
    """Calcula el factor de analogía de `item` a partir del `historial`.

    Devuelve un factor para el ítem completo y, aparte, un factor propio para cada tarea
    que tenga al menos `min_comparables` vecinos con horas de esa tarea. El backend usa el
    factor de la tarea cuando existe y el del ítem cuando no.
    """
    cfg = cfg or Config()
    if not item.get("tipo_trabajo"):
        raise ValueError("El ítem necesita 'tipo_trabajo'.")

    # 1) Ítems del historial comparables: mismo tipo, medidos y con información en común.
    cercanos: list[tuple[float, str, Mapping[str, Any]]] = []
    for entrada in historial:
        if not _puede_compararse(entrada, item):
            continue
        resultado = distancia(item, entrada["item"], cfg)
        if resultado is None:
            continue
        dist, cobertura = resultado
        if cobertura < cfg.min_cobertura:
            continue
        if cfg.distancia_maxima is not None and dist > cfg.distancia_maxima:
            continue
        cercanos.append((dist, str(entrada["item"].get("id")), entrada))

    # 2) Factor del ítem completo: ratio de los totales.
    del_item: list[Candidato] = [
        (d, i, e, e["horas_reales"] / e["horas_reglas"])
        for d, i, e in cercanos
        if _sirve_para_el_item(e)
    ]
    if len(del_item) >= cfg.min_comparables:
        respuesta = {"usa_knn": True, **_factor(del_item, cfg)}
        respuesta["motivo"] = (
            f"Corrección con los {min(cfg.k, len(del_item))} ítems más parecidos "
            f"de {len(del_item)} comparables."
        )
    else:
        respuesta = {
            "usa_knn": False,
            "factor_analogia": 1.0,
            "factor_min": None,
            "factor_max": None,
            "confianza": "baja",
            "comparables": len(del_item),
            "referencias": [],
            "motivo": (
                f"Solo {len(del_item)} comparables; se necesitan {cfg.min_comparables} "
                "o más. Se usan solo las reglas."
            ),
        }

    # 3) Factor propio de cada tarea, solo con los vecinos que registraron esa tarea.
    tareas = sorted({t for _, _, e in cercanos for t in (e.get("por_tarea") or {})})
    por_tarea: dict[str, dict[str, Any]] = {}
    for tarea in tareas:
        candidatos: list[Candidato] = []
        for d, i, e in cercanos:
            horas = _horas_de_tarea(e, tarea)
            if horas:
                candidatos.append((d, i, e, horas[0] / horas[1]))
        if len(candidatos) >= cfg.min_comparables:
            por_tarea[tarea] = _factor(candidatos, cfg)

    respuesta["factores_por_tarea"] = por_tarea
    if por_tarea:
        respuesta["motivo"] += (
            f" Factor propio para: {', '.join(por_tarea)}. "
            "El resto de las tareas usa el factor del ítem."
        )
    respuesta["version_modelo"] = VERSION_MODELO
    return respuesta
