from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Modelo(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class ItemIn(_Modelo):
    """Datos del ítem que manda el backend.

    Los totales (`uniones`, `peso_kg`, `anclajes`, …) son de todo el ítem y se usan tal cual.
    Las medidas (`ancho_m`, `alto_m`) y las características son de UNA unidad: se multiplican
    por `cantidad`.
    """

    cantidad: int = Field(default=1, ge=1)
    tipo_trabajo: str | None = None
    ancho_m: float | None = Field(default=None, ge=0)
    alto_m: float | None = Field(default=None, ge=0)
    peso_kg: float | None = Field(default=None, ge=0)
    metros_perfil: float | None = Field(default=None, ge=0)
    # Fracción (0..1) de las barras del ítem que son caño hueco; sin dato, las reglas que la usan
    # no se calculan (dato_faltante).
    proporcion_hueco: float | None = Field(default=None, ge=0, le=1)
    cantidad_barras: float | None = Field(default=None, ge=0)
    m2_chapa: float | None = Field(default=None, ge=0)
    superficie_m2: float | None = Field(default=None, ge=0)
    n_cortes: int | None = Field(default=None, ge=0)
    perforaciones: int | None = Field(default=None, ge=0)
    uniones: int | None = Field(default=None, ge=0)
    metros_soldadura: float | None = Field(default=None, ge=0)
    cant_herrajes: int | None = Field(default=None, ge=0)
    anclajes: int | None = Field(default=None, ge=0)
    complejidad: Literal["sencillo", "intermedio", "complejo"] | None = None
    proceso_soldadura: str | None = None
    tipo_cordon: str | None = None
    terminacion: str | None = None
    tercerizado: list[str] = Field(default_factory=list)
    lleva_colocacion: bool | None = None
    altura_colocacion_m: float | None = Field(default=None, ge=0)
    caracteristicas: dict[str, Any] = Field(default_factory=dict)


class TareaIn(_Modelo):
    regla_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    tiempo_fijo_min: float | None = Field(default=None, ge=0)
    minutos_por_unidad: float | None = Field(default=None, ge=0)
    # Minutos por unidad de cada rol; un rol sin valor no participa.
    min_oficial: float | None = Field(default=None, ge=0)
    min_medio_oficial: float | None = Field(default=None, ge=0)
    min_peon: float | None = Field(default=None, ge=0)
    se_cuenta_por: str | None = Field(default=None, min_length=1)
    tarea: str | None = None
    factor_complejidad: float = Field(default=1.0, gt=0)
    cantidad: float | None = Field(default=None, ge=0)

    def minutos_por_rol(self) -> dict[str, float] | None:
        roles = {
            "oficial": self.min_oficial,
            "medio_oficial": self.min_medio_oficial,
            "peon": self.min_peon,
        }
        # Un rol en 0 o sin valor no participa; sin ningún rol la tarea es manual común.
        roles = {r: m for r, m in roles.items() if m}
        return roles or None

    @model_validator(mode="after")
    def validar_origen_regla(self):
        roles = self.minutos_por_rol()
        if roles and self.minutos_por_unidad is not None:
            raise ValueError("indique minutos_por_unidad o los minutos por rol, no ambos")
        if self.regla_id is None and (
            self.tiempo_fijo_min is None or (self.minutos_por_unidad is None and not roles)
        ):
            raise ValueError("indique regla_id o los tiempos de la tarea")
        return self


class ItemCalculoIn(ItemIn):
    """Un ítem del cálculo, identificado por `id` (se devuelve igual en la respuesta).

    Sin `tareas`, se aplican todas las reglas activas.
    """

    id: int | str
    tareas: list[TareaIn] = Field(default_factory=list)


class EstimacionIn(_Modelo):
    # Sin tareas, el backend manda solo el ítem y este módulo usa todas las reglas activas.
    tareas: list[TareaIn] = Field(default_factory=list)
    item: ItemIn | None = None
    distancia_km: float | None = Field(default=None, ge=0)
    margen_error_pct: float | None = Field(default=None, ge=0, le=100)
    # Todos los ítems del cálculo en un request: respuesta `EstimacionCalculoOut`, sin margen.
    items: list[ItemCalculoIn] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validar_contenido(self):
        if self.items is not None:
            if self.tareas or self.item is not None or self.margen_error_pct is not None:
                raise ValueError(
                    "con `items` no se envían `tareas`, `item` ni `margen_error_pct`: "
                    "las tareas van dentro de cada ítem y el margen lo suma el backend"
                )
            ids = [i.id for i in self.items]
            if len(set(ids)) != len(ids):
                raise ValueError("los `id` de los ítems no se pueden repetir")
        elif not self.tareas and self.item is None:
            raise ValueError("indique al menos una tarea o los datos del ítem")
        return self


class CondicionOut(BaseModel):
    """Una parte de la condición de la regla con el valor del ítem que permitió aplicarla."""

    campo: str
    operador: str
    valor_regla: str
    valor_item: Any = None


class TareaCalculadaOut(BaseModel):
    regla_id: int | None
    tarea: str | None
    se_cuenta_por: str | None
    cantidad: float
    horas: float
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    explicacion: str
    horas_min: float
    horas_max: float
    rango_min: float = 1.0
    rango_max: float = 1.0
    # Explicación estructurada: H = (T + Q·C)·F / 60 (Q es `cantidad`).
    tiempo_preparacion_min: float = 0.0  # T
    minutos_por_unidad: float = 0.0  # C, suma de los roles
    factor_complejidad: float = 1.0  # F
    minutos_por_rol: dict[str, float] = Field(default_factory=dict)  # C de cada rol
    rol_preparacion: str | None = None  # rol que lleva T
    condicion: str | None = None  # texto de la condición de la regla (None = sin condición)
    condiciones: list[CondicionOut] = Field(default_factory=list)


class TareaOmitidaOut(BaseModel):
    """Lo que no se calculó (`sin_calcular`) o la regla que no aplica (`no_aplica`).

    `tipo` en `sin_calcular`: `dato_faltante`, `ambigua`, `condicion_invalida` (dejan el ítem
    `parcial`) y `sin_regla` (no). En `no_aplica`: `condicion_no_cumple` e `inactiva`.
    """

    regla_id: int | None
    tarea: str | None
    motivo: str
    tipo: str
    condicion: str | None = None
    regla_ids: list[int] = Field(default_factory=list)  # reglas en conflicto (`ambigua`)


class EstimacionOut(BaseModel):
    horas_por_tarea: list[float]
    horas_reglas: float
    horas_sugeridas: float
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    horas_min: float
    horas_max: float
    parcial: bool
    detalle: list[TareaCalculadaOut] = Field(default_factory=list)
    sin_calcular: list[TareaOmitidaOut] = Field(default_factory=list)
    no_aplica: list[TareaOmitidaOut] = Field(default_factory=list)


class RepartoOut(BaseModel):
    """Parte del traslado del cálculo que le toca al ítem (ya incluida en `calculo`)."""

    horas: float = 0.0
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    horas_min: float = 0.0
    horas_max: float = 0.0


class ResultadoItemOut(BaseModel):
    """Tareas propias del ítem. El traslado va en `calculo`; su parte, en `traslado_asignado`."""

    id: int | str
    parcial: bool
    horas_reglas: float
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    horas_min: float
    horas_max: float
    detalle: list[TareaCalculadaOut] = Field(default_factory=list)
    sin_calcular: list[TareaOmitidaOut] = Field(default_factory=list)
    no_aplica: list[TareaOmitidaOut] = Field(default_factory=list)
    traslado_asignado: RepartoOut = Field(default_factory=RepartoOut)


class BloqueCalculoOut(BaseModel):
    """Tareas por cálculo (traslado), contadas una sola vez."""

    horas_reglas: float
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    horas_min: float
    horas_max: float
    detalle: list[TareaCalculadaOut] = Field(default_factory=list)
    sin_calcular: list[TareaOmitidaOut] = Field(default_factory=list)
    no_aplica: list[TareaOmitidaOut] = Field(default_factory=list)


class EstimacionCalculoOut(BaseModel):
    """Totales = suma de los ítems + `calculo`. Sin margen."""

    items: list[ResultadoItemOut]
    calculo: BloqueCalculoOut
    horas_reglas: float
    horas_por_rol: dict[str, float] = Field(default_factory=dict)
    horas_min: float
    horas_max: float
    parcial: bool
