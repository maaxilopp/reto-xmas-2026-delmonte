"""Motor de inferencia: H = (T + Σ Q·C) · F. El k-NN no va acá: lo hace el módulo de IA.

El rango mínimo–máximo también es determinista. Sale de la misma regla y de los mismos
roles, variando solamente los minutos por unidad de soldadura de cada rol:

    Mínimo = (T + Q · C · rango_min) · F / 60
    Máximo = (T + Q · C · rango_max) · F / 60

En cada rol, `T` queda igual y solo varía su `Q·C`. Los factores se leen de la tabla
`parametro`; no se escriben en el código. En las tareas que no son de soldadura, o cuando
el ítem no trae el proceso, mínimo = máximo = horas normales.
"""

import math
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

ROLES = ("oficial", "medio_oficial", "peon")  # de mayor a menor categoría

# Claves de `parametro` que definen el rango de soldadura. Solo se usan las de soldadura.
CLAVES_RANGO_SOLDADURA: dict[str, tuple[str, str]] = {
    "electrodo": ("rango_min_electrodo", "rango_max_electrodo"),
    "mig": ("rango_min_mig", "rango_max_mig"),
    "tig": ("rango_min_tig", "rango_max_tig"),
}


class ParametroInvalido(ValueError):
    """Un parámetro de la tabla `parametro` falta o no tiene un valor usable.

    Igual que el resto de los parámetros, un factor de rango mal cargado no se ignora:
    se avisa cuál es para que no se calcule en silencio con un valor inventado.
    """

    def __init__(self, clave: str, motivo: str) -> None:
        self.clave = clave
        self.motivo = motivo
        super().__init__(f"el parámetro '{clave}' {motivo}")


CLAVE_FACTOR_TIPOLOGIA = "factor_tipologia_compleja"
RUBRO_FABRICACION = "taller"
HOJAS_COMPLEJAS = frozenset({"celosia", "francesa"})
# Códigos de tipo_trabajo del backend (el resto no cambia de tipología por sí solo).
TIPOS_COMPLEJOS_CURVOS = frozenset({"alero"})


def normalizar(valor: object) -> str:
    """Minúsculas, sin tildes y sin espacios en los bordes, para comparar textos."""
    sin_tildes = unicodedata.normalize("NFD", str(valor)).encode("ascii", "ignore").decode()
    return sin_tildes.strip().lower()


def es_tipologia_compleja(tipo_trabajo: str | None, caracteristicas: Mapping[str, object]) -> bool:
    """Hoja celosía/francesa, o tipo de trabajo curvo (alero con forma curva)."""
    hoja = caracteristicas.get("tipo_hoja")
    forma = caracteristicas.get("forma")
    if hoja is not None and normalizar(hoja) in HOJAS_COMPLEJAS:
        return True
    return (
        tipo_trabajo is not None
        and normalizar(tipo_trabajo) in TIPOS_COMPLEJOS_CURVOS
        and forma is not None
        and normalizar(forma) == "curvo"
    )


def factor_con_tipologia(factor: float, rubro: str, manual: bool, multiplicador: float) -> float:
    """El multiplicador de tipología solo toca fabricación y nunca un factor manual."""
    if manual or normalizar(rubro) != RUBRO_FABRICACION:
        return factor
    return factor * multiplicador


@dataclass(frozen=True)
class Regla:
    """Una regla de tiempo de Delmonte para una tarea y una categoría (en minutos).

    `minutos_por_rol` desglosa los minutos por unidad que ya están sumados en
    `minutos_por_unidad`. Es opcional: las reglas manuales usan un único rol.
    """

    tiempo_fijo_min: float
    minutos_por_unidad: float
    factor_complejidad: float = 1.0
    regla_id: int | None = None
    se_cuenta_por: str | None = None
    condicion: str | None = None
    tarea: str | None = None
    activa: bool | None = None
    # Minutos por unidad de cada rol; `minutos_por_unidad` es su suma. None = rol desconocido.
    minutos_por_rol: Mapping[str, float] | None = None
    rubro: str | None = None


def es_por_calculo(regla: Regla) -> bool:
    """El traslado es de la obra, no del ítem: se cuenta una sola vez por cálculo."""
    return (
        normalizar(regla.rubro or "") == "traslado"
        or normalizar(regla.tarea or "") == "traslado"
        or normalizar(regla.se_cuenta_por or "") == "km"
    )


@dataclass(frozen=True)
class RangoHoras:
    """Horas centrales y sus límites mínimo/máximo por reglas (sin margen ni k-NN)."""

    horas: float
    minimo: float
    maximo: float
    rango_min: float = 1.0
    rango_max: float = 1.0


@dataclass(frozen=True)
class FactoresRango:
    """Factores aplicados a los minutos por unidad y las claves de `parametro` usadas."""

    minimo: float = 1.0
    maximo: float = 1.0
    clave_min: str | None = None
    clave_max: str | None = None

    @property
    def aplica(self) -> bool:
        return self.clave_min is not None or self.clave_max is not None


def horas_por_reglas(regla: Regla, cantidad: float) -> float:
    """Horas-persona que da una regla para una cantidad (uniones, m², piezas…)."""
    if cantidad < 0:
        raise ValueError("la cantidad no puede ser negativa")
    minutos = (
        regla.tiempo_fijo_min + cantidad * regla.minutos_por_unidad
    ) * regla.factor_complejidad
    return minutos / 60


def _minutos_soldadura_por_rol(regla: Regla, cantidad: float) -> dict[str, float]:
    """Minutos de soldadura (Q·C) de cada rol que participa, en orden de `ROLES`."""
    if cantidad < 0:
        raise ValueError("la cantidad no puede ser negativa")
    if regla.minutos_por_rol is None:
        return {}
    return {
        rol: cantidad * minutos
        for rol in ROLES
        if (minutos := regla.minutos_por_rol.get(rol, 0)) > 0
    }


def horas_por_rol(regla: Regla, cantidad: float) -> dict[str, float]:
    """Horas de cada rol que participa. T va una sola vez, al rol de mayor categoría."""
    minutos = _minutos_soldadura_por_rol(regla, cantidad)
    if regla.minutos_por_rol is None:
        return {}  # no se inventa el rol
    if regla.tiempo_fijo_min > 0:
        destino = next(iter(minutos), "oficial")
        minutos[destino] = minutos.get(destino, 0) + regla.tiempo_fijo_min
    return {rol: m * regla.factor_complejidad / 60 for rol, m in minutos.items()}


def horas_por_rol_con_rango(
    regla: Regla,
    cantidad: float,
    rango_min: float = 1.0,
    rango_max: float = 1.0,
) -> dict[str, RangoHoras]:
    """Rango por rol: se escala solo el `Q·C` de cada rol; `T` queda igual y en su rol.

    Si la regla no trae desglose por rol (tarea manual), devuelve `{}`: el llamador usa el
    rango de la regla completa. Un rol sin minutos no participa y no aparece.
    """
    minutos = _minutos_soldadura_por_rol(regla, cantidad)
    if regla.minutos_por_rol is None:
        return {}

    preparacion = max(float(regla.tiempo_fijo_min), 0.0)
    if not minutos:
        if preparacion <= 0:
            return {}
        return {
            "oficial": _rango_horas(
                preparacion, 0.0, regla.factor_complejidad, rango_min, rango_max
            )
        }

    destino = next(iter(minutos), "oficial") if preparacion > 0 else None
    return {
        rol: _rango_horas(
            preparacion if rol == destino else 0.0,
            minutos[rol],
            regla.factor_complejidad,
            rango_min,
            rango_max,
        )
        for rol in minutos
    }


def horas_con_rango(
    regla: Regla,
    cantidad: float,
    rango_min: float = 1.0,
    rango_max: float = 1.0,
) -> RangoHoras:
    """Horas centrales, mínimo y máximo de la regla completa (sin desglose por rol)."""
    if cantidad < 0:
        raise ValueError("la cantidad no puede ser negativa")
    return _rango_horas(
        regla.tiempo_fijo_min,
        cantidad * regla.minutos_por_unidad,
        regla.factor_complejidad,
        rango_min,
        rango_max,
    )


def _rango_horas(
    preparacion: float,
    soldadura: float,
    factor_complejidad: float,
    rango_min: float,
    rango_max: float,
) -> RangoHoras:
    """Aplica el rango a una parte de la regla: `T` fijo y solo varía `Q·C`."""
    horas = (preparacion + soldadura) * factor_complejidad / 60
    minimo = (preparacion + soldadura * rango_min) * factor_complejidad / 60
    maximo = (preparacion + soldadura * rango_max) * factor_complejidad / 60
    return RangoHoras(
        horas=horas,
        minimo=minimo,
        maximo=maximo,
        rango_min=rango_min,
        rango_max=rango_max,
    )


def sumar_por_rol(filas: Iterable[Mapping[str, float]]) -> dict[str, float]:
    """Suma horas por rol, en orden de ROLES y solo los roles presentes."""
    filas = list(filas)
    return {r: sum(f[r] for f in filas if r in f) for r in ROLES if any(r in f for f in filas)}


def horas_sugeridas(horas_base: float, margen_error_pct: float) -> float:
    """El margen va sobre las horas, no sobre el precio.

    No se usa para construir el rango: el rango sale de las reglas, no del margen.
    """
    return horas_base * (1 + margen_error_pct / 100)


def factores_rango_soldadura(
    tarea: str | None,
    proceso_soldadura: str | None,
    parametros: Mapping[str, str] | None = None,
) -> FactoresRango:
    """Factores del rango para una tarea de soldadura, leídos de `parametro`.

    Solo aplica a la tarea `soldadura`. En el resto de las tareas, o si el proceso no es
    exactamente electrodo/MIG/TIG, devuelve 1 y 1 (mínimo = máximo = horas normales).

    Si el proceso es válido, las dos claves del rango tienen que existir y ser números
    finitos mayores que 0. Si falta alguna, o si el mínimo supera al máximo, se levanta
    `ParametroInvalido` indicando la clave: no se calcula en silencio con un valor inventado.
    """
    if not _es_soldadura(tarea):
        return FactoresRango()

    proceso = _proceso_soldadura(proceso_soldadura)
    if proceso is None:
        return FactoresRango()
    clave_min, clave_max = CLAVES_RANGO_SOLDADURA[proceso]
    params = parametros or {}
    minimo = _parametro_float(params, clave_min)
    maximo = _parametro_float(params, clave_max)
    if minimo > maximo:
        raise ParametroInvalido(
            clave_min,
            f"no puede ser mayor que '{clave_max}' ({minimo:g} > {maximo:g})",
        )
    if minimo > 1:
        raise ParametroInvalido(clave_min, "debe ser menor o igual que 1")
    if maximo < 1:
        raise ParametroInvalido(clave_max, "debe ser mayor o igual que 1")
    return FactoresRango(
        minimo=minimo,
        maximo=maximo,
        clave_min=clave_min,
        clave_max=clave_max,
    )


CLAVE_FACTOR_PESO_TRASLADO = "traslado_factor_peso_por_tonelada"


def factor_peso_traslado(parametros: Mapping[str, str] | None, peso_total_kg: float) -> float:
    """Recargo del traslado por peso: `1 + factor × toneladas`. Sin el parámetro, 1."""
    if parametros is None or parametros.get(CLAVE_FACTOR_PESO_TRASLADO) is None:
        return 1.0
    raw = parametros[CLAVE_FACTOR_PESO_TRASLADO]
    try:
        factor = float(str(raw).strip().replace(",", "."))
    except ValueError:
        raise ParametroInvalido(
            CLAVE_FACTOR_PESO_TRASLADO, f"no es un número válido: {raw!r}"
        ) from None
    if not math.isfinite(factor) or factor < 0:
        raise ParametroInvalido(
            CLAVE_FACTOR_PESO_TRASLADO, f"debe ser un número finito mayor o igual que 0: {raw!r}"
        )
    return 1 + factor * peso_total_kg / 1000


def _es_soldadura(tarea: str | None) -> bool:
    return bool(tarea) and "soldadura" in str(tarea).strip().lower()


def _proceso_soldadura(proceso: str | None) -> str | None:
    if not proceso:
        return None
    valor = str(proceso).strip().lower()
    return valor if valor in CLAVES_RANGO_SOLDADURA else None


def _parametro_float(parametros: Mapping[str, str], clave: str) -> float:
    """Lee un factor de `parametro`; si falta o no sirve, avisa cuál es."""
    raw = parametros.get(clave)
    if raw is None:
        raise ParametroInvalido(clave, "no existe en la tabla parametro")
    try:
        valor = float(str(raw).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise ParametroInvalido(clave, f"no es un número válido: {raw!r}") from None
    if not math.isfinite(valor) or valor <= 0:
        raise ParametroInvalido(clave, f"debe ser un número finito mayor que 0 (valor: {raw!r})")
    return valor
