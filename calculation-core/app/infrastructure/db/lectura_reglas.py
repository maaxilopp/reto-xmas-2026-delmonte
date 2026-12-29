import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.estimacion import CLAVE_FACTOR_TIPOLOGIA, ParametroInvalido, Regla

_COLUMNAS_REGLA = """
    rt.id,
    rt.tarea_id,
    t.nombre AS tarea_nombre,
    t.rubro,
    rt.se_cuenta_por,
    rt.condicion,
    rt.preparacion_min,
    rt.min_oficial,
    rt.min_medio_oficial,
    rt.min_peon,
    rt.activa
"""


@dataclass(frozen=True)
class TareaDb:
    id: int
    nombre: str
    rubro: str
    activa: bool


@dataclass(frozen=True)
class ReglaDb:
    regla: Regla
    tarea_id: int
    tarea_nombre: str
    rubro: str
    se_cuenta_por: str
    condicion: str | None
    preparacion_min: float = 0.0
    min_oficial: float = 0.0
    min_medio_oficial: float = 0.0
    min_peon: float = 0.0


@dataclass(frozen=True)
class ContextoReglasDb:
    reglas: list[ReglaDb]
    roles: dict[int, str]
    parametros: dict[str, str]
    tareas: dict[int, TareaDb] = field(default_factory=dict)


class LectorReglasDb:
    """Lee regla_tiempo, tarea, rol y parametro de PostgreSQL en modo solo lectura."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self._solo_lectura = False

    def _asegurar_solo_lectura(self) -> None:
        """Marca la transacción como READ ONLY una sola vez por sesión."""
        if self._solo_lectura:
            return
        info = getattr(self.db, "info", None)
        if isinstance(info, dict) and info.get("lectura_reglas_solo_lectura"):
            self._solo_lectura = True
            return
        self.db.execute(text("SET TRANSACTION READ ONLY"))
        if isinstance(info, dict):
            info["lectura_reglas_solo_lectura"] = True
        self._solo_lectura = True

    def leer_contexto(self) -> ContextoReglasDb:
        """Carga todas las reglas y tareas activas, más roles y parámetros."""
        self._asegurar_solo_lectura()

        filas_tareas = _todas(
            self.db.execute(
                text(
                    """
                    SELECT id, nombre, rubro, activa
                    FROM tarea
                    WHERE activa IS TRUE
                    ORDER BY id ASC
                    """
                )
            ).mappings()
        )
        tareas = {
            int(fila.get("id")): TareaDb(
                id=int(fila.get("id")),
                nombre=_texto(fila, "nombre"),
                rubro=_texto(fila, "rubro"),
                activa=bool(fila.get("activa", True)),
            )
            for fila in filas_tareas
            if fila.get("id") is not None
        }

        filas_reglas = _todas(
            self.db.execute(
                text(
                    f"""
                    SELECT {_COLUMNAS_REGLA}
                    FROM regla_tiempo rt
                    INNER JOIN tarea t ON t.id = rt.tarea_id
                    WHERE rt.activa IS TRUE
                      AND t.activa IS TRUE
                    ORDER BY rt.id ASC
                    """
                )
            ).mappings()
        )
        reglas = [_regla_desde_fila(fila) for fila in filas_reglas]

        return ContextoReglasDb(
            reglas=reglas,
            roles=self._leer_roles(),
            parametros=self._leer_parametros(),
            tareas=tareas,
        )

    def leer_reglas_por_ids(self, ids: Iterable[int]) -> ContextoReglasDb:
        """Carga las reglas pedidas (con su tarea), roles y parámetros."""
        self._asegurar_solo_lectura()
        reglas: list[ReglaDb] = []
        vistos: set[int] = set()
        for regla_id in ids:
            if regla_id in vistos:
                continue
            vistos.add(regla_id)
            fila = (
                self.db.execute(
                    text(
                        f"""
                        SELECT {_COLUMNAS_REGLA}
                        FROM regla_tiempo rt
                        INNER JOIN tarea t ON t.id = rt.tarea_id
                        WHERE rt.id = :regla_id
                        LIMIT 1
                        """
                    ),
                    {"regla_id": regla_id},
                )
                .mappings()
                .first()
            )
            if fila is not None:
                reglas.append(_con_id(_regla_desde_fila(fila), regla_id))

        return ContextoReglasDb(
            reglas=reglas,
            roles=self._leer_roles(),
            parametros=self._leer_parametros(),
            tareas=_tareas_de_reglas(reglas),
        )

    def leer_regla(self, regla_id: int) -> ReglaDb | None:
        """Devuelve una regla por id, con los datos de su tarea."""
        self._asegurar_solo_lectura()
        fila = (
            self.db.execute(
                text(
                    f"""
                    SELECT {_COLUMNAS_REGLA}
                    FROM regla_tiempo rt
                    INNER JOIN tarea t ON t.id = rt.tarea_id
                    WHERE rt.id = :regla_id
                    LIMIT 1
                    """
                ),
                {"regla_id": regla_id},
            )
            .mappings()
            .first()
        )
        return None if fila is None else _con_id(_regla_desde_fila(fila), regla_id)

    def _leer_roles(self) -> dict[int, str]:
        filas = _todas(
            self.db.execute(
                text(
                    """
                    SELECT id, nombre
                    FROM rol
                    WHERE activo IS TRUE
                    ORDER BY id ASC
                    """
                )
            ).mappings()
        )
        roles: dict[int, str] = {}
        for fila in filas:
            if fila.get("id") is None or fila.get("nombre") is None:
                continue
            roles[int(fila["id"])] = str(fila["nombre"])
        return roles

    def _leer_parametros(self) -> dict[str, str]:
        filas = _todas(
            self.db.execute(
                text(
                    """
                    SELECT clave, valor
                    FROM parametro
                    ORDER BY clave ASC
                    """
                )
            ).mappings()
        )
        parametros: dict[str, str] = {}
        for fila in filas:
            if fila.get("clave") is None or fila.get("valor") is None:
                continue
            parametros[str(fila["clave"])] = str(fila["valor"])
        return parametros

    def obtener_codigo_tipo_trabajo(self, tipo_trabajo_id: int | None) -> str | None:
        if tipo_trabajo_id is None:
            return None
        self._asegurar_solo_lectura()
        fila = (
            self.db.execute(
                text(
                    """
                    SELECT codigo
                    FROM tipo_trabajo
                    WHERE id = :tipo_trabajo_id
                      AND activo IS TRUE
                    LIMIT 1
                    """
                ),
                {"tipo_trabajo_id": tipo_trabajo_id},
            )
            .mappings()
            .first()
        )
        if not fila or fila.get("codigo") is None:
            return None
        return str(fila["codigo"])

    @staticmethod
    def obtener_float_parametro(parametros: Mapping[str, str], clave: str, defecto: float) -> float:
        """Devuelve el parámetro como número; si está y no es válido, avisa cuál es."""
        raw: Any = parametros.get(clave)
        if raw is None:
            return defecto
        try:
            valor = float(str(raw).strip())
        except (TypeError, ValueError):
            raise ParametroInvalido(clave, f"no es un número válido: {raw!r}") from None
        if not math.isfinite(valor):
            raise ParametroInvalido(clave, f"no es un número finito: {raw!r}")
        return valor

    @staticmethod
    def obtener_int_parametro(parametros: Mapping[str, str], clave: str, defecto: int) -> int:
        raw: Any = parametros.get(clave)
        if raw is None:
            return defecto
        try:
            return int(float(str(raw).strip()))
        except ValueError:
            return defecto

    @classmethod
    def obtener_factor_tipologia(cls, parametros: Mapping[str, str]) -> float:
        """Multiplicador de tipología compleja; exige el parámetro, finito y > 0."""
        clave = CLAVE_FACTOR_TIPOLOGIA
        if parametros.get(clave) is None:
            raise ParametroInvalido(clave, "no existe en la tabla parametro")
        factor = cls.obtener_float_parametro(parametros, clave, 1.0)
        if factor <= 0:
            raise ParametroInvalido(
                clave, f"debe ser un número finito mayor que 0 (valor: {parametros[clave]!r})"
            )
        return factor

    @classmethod
    def obtener_factor_complejidad(
        cls, parametros: Mapping[str, str], complejidad: str | None, defecto: float = 1.0
    ) -> float:
        """Factor de la complejidad del ítem; exige el parámetro y que sea finito y > 0."""
        if not complejidad:
            return defecto
        clave = f"factor_complejidad_{complejidad.strip().lower()}"
        if parametros.get(clave) is None:
            raise ParametroInvalido(clave, "no existe en la tabla parametro")
        factor = cls.obtener_float_parametro(parametros, clave, defecto)
        if factor <= 0:
            raise ParametroInvalido(
                clave, f"debe ser un número finito mayor que 0 (valor: {parametros[clave]!r})"
            )
        return factor


def _regla_desde_fila(fila: Mapping[str, Any]) -> ReglaDb:
    min_oficial = _numero(fila, "min_oficial")
    min_medio_oficial = _numero(fila, "min_medio_oficial")
    min_peon = _numero(fila, "min_peon")
    condicion = fila.get("condicion")
    activa = fila.get("activa")
    regla_id = _numero(fila, "id", 0)
    return ReglaDb(
        regla=Regla(
            tiempo_fijo_min=_numero(fila, "preparacion_min"),
            minutos_por_unidad=min_oficial + min_medio_oficial + min_peon,
            regla_id=int(regla_id) or None,
            se_cuenta_por=_texto(fila, "se_cuenta_por") or None,
            condicion=None if condicion is None else str(condicion),
            tarea=_texto(fila, "tarea_nombre") or None,
            activa=None if activa is None else bool(activa),
            minutos_por_rol={
                "oficial": min_oficial,
                "medio_oficial": min_medio_oficial,
                "peon": min_peon,
            },
            rubro=_texto(fila, "rubro") or None,
        ),
        tarea_id=int(_numero(fila, "tarea_id", 0)),
        tarea_nombre=_texto(fila, "tarea_nombre"),
        rubro=_texto(fila, "rubro"),
        se_cuenta_por=_texto(fila, "se_cuenta_por"),
        condicion=None if condicion is None else str(condicion),
        preparacion_min=_numero(fila, "preparacion_min"),
        min_oficial=min_oficial,
        min_medio_oficial=min_medio_oficial,
        min_peon=min_peon,
    )


def _con_id(regla: ReglaDb, regla_id: int) -> ReglaDb:
    if regla.regla.regla_id is not None:
        return regla
    return replace(regla, regla=replace(regla.regla, regla_id=regla_id))


def _tareas_de_reglas(reglas: list[ReglaDb]) -> dict[int, TareaDb]:
    return {
        regla.tarea_id: TareaDb(
            id=regla.tarea_id,
            nombre=regla.tarea_nombre,
            rubro=regla.rubro,
            activa=True,
        )
        for regla in reglas
        if regla.tarea_id
    }


def _todas(resultado: Any) -> list[Mapping[str, Any]]:
    todas = getattr(resultado, "all", None)
    if callable(todas):
        return list(todas())
    fila = resultado.first()
    return [] if fila is None else [fila]


def _texto(fila: Mapping[str, Any], clave: str, defecto: str = "") -> str:
    valor = fila.get(clave)
    return defecto if valor is None else str(valor)


def _numero(fila: Mapping[str, Any], clave: str, defecto: float = 0.0) -> float:
    valor = fila.get(clave)
    if valor is None:
        return defecto
    try:
        return float(valor)
    except (TypeError, ValueError):
        return defecto
