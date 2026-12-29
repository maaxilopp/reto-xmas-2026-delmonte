from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class CalculoResumenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    nombre: str
    referencia: str | None
    fecha: date
    estado: str
    origen: str
    # Tipos de sus ítems, sin repetir: el tipo es del ítem, no del cálculo.
    tipos_trabajo: list[str]
    # null si todavía no se estimó o no hay horas registradas: no es lo mismo que 0.
    horas_estimadas: Decimal | None
    horas_reales: Decimal | None


class CalculosPaginadosOut(BaseModel):
    items: list[CalculoResumenOut]
    total: int
    page: int
    size: int
    # Cantidad por estado con los demás filtros aplicados, para las pestañas del front.
    conteo_por_estado: dict[str, int]


Nombre = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]+$"),
]
Referencia = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=60, pattern=r"^[^\x00]*$")
]
Origen = Literal["manual", "importado"]
Distancia = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class CalculoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Nombre
    referencia: Referencia | None = None
    origen: Origen
    fecha: date
    distancia_km: Distancia | None = None


class CalculoCrearIn(CalculoIn):
    origen: Origen = "manual"


class CalculoOut(CalculoIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    estado: str


class MaterialItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    material_id: int
    nombre: str | None = None
    cantidad: Decimal


class TipoTrabajoItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class ItemDetalleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nro_item: int
    tipo_trabajo: TipoTrabajoItemOut
    nombre: str
    cantidad: int
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None
    complejidad: str
    proceso_soldadura: str | None = None
    tipo_cordon: str | None = None
    terminacion: str | None = None
    tercerizado: list[str]
    caracteristicas: dict[str, Any]
    lleva_colocacion: bool
    altura_colocacion_m: Decimal | None = None
    peso_kg: Decimal | None = None
    metros_perfil: Decimal | None = None
    cantidad_barras: int | None = None
    m2_chapa: Decimal | None = None
    superficie_m2: Decimal | None = None
    n_cortes: int | None = None
    perforaciones: int | None = None
    uniones: int | None = None
    metros_soldadura: Decimal | None = None
    cant_herrajes: int | None = None
    anclajes: int | None = None
    registro_completo: bool
    # Totales del ítem, para la tabla de la ficha. null: todavía no hay dato.
    horas_sugeridas: Decimal | None
    horas_ajustadas: Decimal | None  # las ajustadas, más las sugeridas de lo que no se ajustó
    horas_reales: Decimal | None
    materiales: list[MaterialItemOut]


class DetalleEstimacionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    item_nro: int | None = None
    item_nombre: str | None = None
    tarea_id: int
    tarea_nombre: str | None = None
    rol_id: int
    rol_nombre: str | None = None
    regla_id: int | None = None
    explicacion: dict | None = None
    horas_reglas: Decimal
    factor_analogia: Decimal | None = None
    horas_sugeridas: Decimal
    horas_ajustadas: Decimal | None = None
    motivo_ajuste: str | None = None
    horas_min: Decimal | None = None
    horas_max: Decimal | None = None
    metodo: str


class ReglaTiempoAplicadaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarea_id: int
    tarea_nombre: str | None = None
    se_cuenta_por: str
    condicion: str | None = None
    preparacion_min: Decimal
    min_oficial: Decimal
    min_medio_oficial: Decimal
    min_peon: Decimal
    activa: bool
    estado_medicion: str | None = None


class ReferenciaKNOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: int
    item_historico_id: int
    item_historico_nombre: str | None = None
    calculo_historico_id: int | None = None
    calculo_historico_nombre: str | None = None
    similitud: Decimal
    ratio: Decimal
    posicion: int


class EstimacionDetalleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    calculo_id: int
    creado_en: datetime
    margen_error_pct: Decimal
    tipo: str
    es_definitiva: bool
    version_reglas: str
    version_modelo: str | None = None
    metodo: str
    aviso: str | None = None
    confianza: str
    horas_min: Decimal | None = None
    horas_max: Decimal | None = None
    total_horas: Decimal
    horas_ajustadas: Decimal | None = None
    motivo_ajuste: str | None = None
    detalles: list[DetalleEstimacionOut]
    reglas_aplicadas: list[ReglaTiempoAplicadaOut]
    referencias_knn: list[ReferenciaKNOut]


class RegistroHorasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    nro_registro: int
    item_id: int
    item_nro: int | None = None
    item_nombre: str | None = None
    tarea_id: int | None = None
    tarea_nombre: str | None = None
    rol_id: int | None = None
    rol_nombre: str | None = None
    horas: Decimal
    fecha: date
    fuente: str
    es_medido: bool
    registrado_en: datetime
    notas: str | None = None


class CalculoDetalleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    nombre: str
    referencia: str | None = None
    fecha: date
    estado: str
    origen: str
    distancia_km: Decimal | None = None
    creado_en: datetime
    items: list[ItemDetalleOut]
    ultima_estimacion: EstimacionDetalleOut | None = None
    horas_reales: list[RegistroHorasOut]
