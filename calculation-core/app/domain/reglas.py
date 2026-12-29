"""Cómo se lee una regla de tiempo: su condición y lo que cuenta.

Adaptado de `delmonte_ia/delmonte/reglas.py` (código del equipo de IA, 9/12).

La condición se escribe como texto con una forma fija, para que la pueda evaluar el código:

    tipo_trabajo=porton; proceso_soldadura=mig|tig; ancho_m<=3

- Las partes se separan con ";" y tienen que cumplirse todas.
- Operadores: =  !=  <  <=  >  >=
- Con "=" o "!=", "a|b" quiere decir "a o b".
- La variable puede ser un campo del ítem o una de sus características.

`cantidad_contada` calcula Q, lo que cuenta la regla (uniones, metros, m², piezas, herrajes,
anclajes, km…). Devuelve `None` cuando falta el dato: la regla no se calcula, no se toma como 0.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

_PATRON = re.compile(r"^\s*(\w+)\s*(<=|>=|!=|=|<|>)\s*(.+?)\s*$")

# Qué puede contar una regla.
#   Totales del ítem: se usan tal cual.
TOTALES = {
    "uniones",
    "anclajes",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "cant_herrajes",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "metros_soldadura",
}
#   Datos de UNA unidad: se multiplican por la cantidad.
POR_UNIDAD = {"ancho_m", "alto_m"}
#   Especiales: unidad = cada unidad igual; item = una vez por ítem; km = distancia del cálculo.
ESPECIALES = {"unidad", "item", "km"}

# Nombres que usan las planillas y el backend, llevados al campo del ítem.
ALIASES = {
    "cortes": "n_cortes",
    "puntos de unión": "uniones",
    "puntos de union": "uniones",
    "puntos_union": "uniones",
    "metros": "metros_perfil",
    "kilos": "peso_kg",
    "m2": "superficie_m2",
    "m²": "superficie_m2",
    "metros de soldadura": "metros_soldadura",
    "metros soldadura": "metros_soldadura",
    "superficie": "superficie_m2",
    "herrajes": "cant_herrajes",
    "barras": "cantidad_barras",
    "piezas": "unidad",
    "unidades": "unidad",
    "ancho": "ancho_m",
    "alto": "alto_m",
}

# Campos permitidos en condiciones (modelo del ítem + características conocidas).
# Lista acordada con el backend (ver #41 backend).
CAMPOS_PERMITIDOS = {
    # identificación / tipo
    "tipo_trabajo",
    "cantidad",
    # medidas y totales del ítem
    "ancho_m",
    "alto_m",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "uniones",
    "metros_soldadura",
    "cant_herrajes",
    "anclajes",
    # proceso / acabado
    "complejidad",
    "proceso_soldadura",
    "tipo_cordon",
    "terminacion",
    "tercerizado",
    "lleva_colocacion",
    "altura_colocacion_m",
    "proporcion_hueco",
    # características (propias del tipo de trabajo): las de CARACTERISTICAS_POR_TIPO del backend
    "movimiento",
    "tipo_hoja",
    "cantidad_hojas",
    "chapa_doble",
    "puerta_peatonal",
    "automatizacion_por_herreria",
    "pano_fijo",
    "diseno",
    "separacion_cm",
    "fijacion",
    "escalones",
    "tipo_escalones",
    "tipo_zanca",
    "tramos",
    "descansos",
    "pilares",
    "caracol",
    "inclinacion",
    "tipo_panel",
    "lineas_o_barrotes",
    "separacion_parantes_m",
    "tramos_curvos",
    "cano_redondo",
    "forma",
    "apoyo",
    "cantidad_apoyos",
    "cubierta_por_herreria",
    "columnas",
    "separacion_correas_m",
    "amurada_a_muro",
    "base",
    "tapa_chapa",
    "tipo_patas",
    "mecanismo",
    "rejilla",
    "brasero",
    "puertas",
    "movimiento_puertas",
    "accesorios",
    "tipo_chimenea",
    "material",
    "codos",
    "sombrerete",
}

# Campos numéricos: únicos a los que se les puede aplicar < <= > >=.
CAMPOS_NUMERICOS = {
    "cantidad",
    "ancho_m",
    "alto_m",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "uniones",
    "metros_soldadura",
    "cant_herrajes",
    "anclajes",
    "altura_colocacion_m",
    "proporcion_hueco",
    "cantidad_hojas",
    "separacion_cm",
    "escalones",
    "tramos",
    "descansos",
    "pilares",
    "lineas_o_barrotes",
    "separacion_parantes_m",
    "cantidad_apoyos",
    "columnas",
    "separacion_correas_m",
    "puertas",
    "accesorios",
    "codos",
}


# Campos booleanos: el valor de la condición es `si`/`no` o `true`/`false`.
CAMPOS_BOOLEANOS = {
    "lleva_colocacion",
    "chapa_doble",
    "puerta_peatonal",
    "automatizacion_por_herreria",
    "pano_fijo",
    "caracol",
    "tramos_curvos",
    "cano_redondo",
    "cubierta_por_herreria",
    "amurada_a_muro",
    "tapa_chapa",
    "brasero",
    "sombrerete",
}
_SI = ("si", "true")
_NO = ("no", "false")


def _numero(texto: Any) -> float | None:
    """Número finito o None (nada de nan/inf ni de textos que no son número)."""
    try:
        n = float(texto)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


@dataclass(frozen=True)
class Parte:
    variable: str
    operador: str
    valor: str


def leer_condicion(texto: str | None, campos_permitidos: set[str] | None = None) -> list[Parte]:
    """Convierte el texto en partes.

    Lanza ValueError si está mal escrita o usa un campo no permitido.
    """
    if not texto:
        return []
    permitidos = CAMPOS_PERMITIDOS if campos_permitidos is None else campos_permitidos
    partes = []
    for trozo in texto.split(";"):
        if not trozo.strip():
            continue
        m = _PATRON.match(trozo)
        if not m:
            raise ValueError(f"no entiendo '{trozo.strip()}' (formato: variable=valor)")
        var, op, val = m.groups()
        if var not in permitidos:
            raise ValueError(f"campo no permitido en condición: '{var}'")
        if op in ("<", "<=", ">", ">="):
            if var not in CAMPOS_NUMERICOS:
                raise ValueError(f"'{var}': la comparación {op} solo aplica a campos numéricos")
            if _numero(val) is None:
                raise ValueError(
                    f"'{var}{op}{val}': para comparar con {op} el valor tiene que ser un número"
                )
        elif var in CAMPOS_NUMERICOS and any(_numero(v) is None for v in val.split("|")):
            raise ValueError(
                f"'{var}{op}{val}': '{var}' es numérico, el valor tiene que ser un número"
            )
        elif var in CAMPOS_BOOLEANOS and any(v.strip() not in (*_SI, *_NO) for v in val.split("|")):
            raise ValueError(f"'{var}{op}{val}': '{var}' es booleano, usá si/no o true/false")
        partes.append(Parte(var, op, val))
    return partes


def _valor(item: Mapping[str, Any], variable: str) -> Any:
    if variable in item:
        return item[variable]
    return (item.get("caracteristicas") or {}).get(variable)


def _igual(actual: Any, esperado: str) -> bool:
    if isinstance(actual, bool):
        return esperado in (*_SI, *_NO) and actual == (esperado in _SI)
    if isinstance(actual, list):  # tercerizado: alcanza con que esté en la lista
        return esperado in actual
    if isinstance(actual, (int, float)):
        n = _numero(esperado)
        return n is not None and float(actual) == n
    return str(actual) == esperado


def _parte_cumple(p: Parte, actual: Any) -> bool:
    if p.operador in ("=", "!="):
        alguno = any(_igual(actual, v.strip()) for v in p.valor.split("|"))
        return alguno == (p.operador == "=")
    a, b = _numero(actual), _numero(p.valor)
    if a is None or b is None or isinstance(actual, bool):
        return False  # dato que no es un número: no cumple
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[p.operador]


def estado_condicion(partes: list[Parte], item: Mapping[str, Any]) -> tuple[str, list[str]]:
    """`cumple`, `no_cumple` o `faltan_datos` (con los campos vacíos del ítem).

    Una parte que falla con el dato presente manda: la regla no aplica aunque falte otro dato.
    """
    faltan: list[str] = []
    for p in partes:
        actual = _valor(item, p.variable)
        if actual is None or actual == "":
            faltan.append(p.variable)
        elif not _parte_cumple(p, actual):
            return "no_cumple", []
    return ("faltan_datos", faltan) if faltan else ("cumple", [])


def cumple(partes: list[Parte], item: Mapping[str, Any]) -> bool:
    """True si el ítem cumple todas las partes. Un dato vacío nunca cumple."""
    return estado_condicion(partes, item)[0] == "cumple"


def condiciones_evaluadas(partes: list[Parte], item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Cada parte de la condición con el valor que tenía el ítem (para explicar la regla)."""
    return [
        {
            "campo": p.variable,
            "operador": p.operador,
            "valor_regla": p.valor,
            "valor_item": _valor(item, p.variable),
        }
        for p in partes
    ]


def _campo(se_cuenta_por: str) -> str:
    clave = se_cuenta_por.strip().lower()
    return ALIASES.get(clave, clave)


class DatoInvalido(ValueError):
    """El ítem trae un dato imposible (negativo): el endpoint lo informa como 422."""


def _cantidad_item(item: Mapping[str, Any]) -> int:
    """Cantidad de piezas del ítem: sin dato vale 1; 0 es válido (Q=0); negativa es error."""
    c = item.get("cantidad")
    cantidad = 1 if c is None else int(c)
    if cantidad < 0:
        raise DatoInvalido("la cantidad del ítem no puede ser negativa")
    return cantidad


def _superficie(item: Mapping[str, Any]) -> float | None:
    """Superficie TOTAL (ancho × alto × cantidad), como el atributo derivado del contrato."""
    ancho = item.get("ancho_m")
    alto = item.get("alto_m")
    if ancho is None or alto is None:
        return None
    return round(float(ancho) * float(alto) * _cantidad_item(item), 4)


def cantidad_contada(
    item: Mapping[str, Any],
    se_cuenta_por: str,
    distancia_km: float | None = None,
) -> float | None:
    """Cuántas unidades cuenta la regla en este ítem. None = falta el dato."""
    campo = _campo(se_cuenta_por)
    cantidad = _cantidad_item(item)
    if campo == "unidad":
        return float(cantidad)
    if campo == "item":
        return 1.0
    if campo == "km":
        if distancia_km is not None and distancia_km < 0:
            raise DatoInvalido("la distancia no puede ser negativa")
        return None if distancia_km is None else float(distancia_km)

    valor = _valor(item, campo)
    if campo == "superficie_m2" and valor is None:
        valor = _superficie(item)
    if valor is None:
        return None

    valor = _numero(valor)
    if valor is None or isinstance(_valor(item, campo), bool):
        return None  # dato que no es un número: se informa como faltante, no como 0
    es_caracteristica = campo in (item.get("caracteristicas") or {})
    if campo in POR_UNIDAD or es_caracteristica:
        return valor * cantidad
    return valor
