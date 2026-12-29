from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.domain.valores import COMPLEJIDAD, PROCESO_SOLDADURA, TERCERIZADO, TERMINACION, TIPO_CORDON

Id = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
Conteo = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
Medida = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
CantidadPositiva = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Nombre = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]+$"),
]
Referencia = Annotated[str, StringConstraints(max_length=60, pattern=r"^[^\x00]*$")]
Notas = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]


class EntradaHistorica(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MaterialHistoricoIn(EntradaHistorica):
    material_id: Id
    cantidad: CantidadPositiva


class HorasHistoricasIn(EntradaHistorica):
    horas: CantidadPositiva
    fecha: date
    es_medido: bool
    rol_id: Id | None = None
    tarea_id: Id | None = None
    notas: Notas | None = None


class ItemHistoricoIn(EntradaHistorica):
    tipo_trabajo_id: Id
    nombre: Nombre
    cantidad: Id = 1
    complejidad: str = "intermedio"
    proceso_soldadura: str | None = None
    tipo_cordon: str | None = None
    terminacion: str | None = None
    tercerizado: list[str] = Field(default_factory=list)
    caracteristicas: dict[str, StrictBool | StrictInt | StrictFloat | str] = Field(
        default_factory=dict
    )
    ancho_m: Medida | None = None
    alto_m: Medida | None = None
    lleva_colocacion: bool = False
    altura_colocacion_m: Medida | None = None
    peso_kg: Medida | None = None
    metros_perfil: Medida | None = None
    cantidad_barras: Conteo | None = None
    m2_chapa: Medida | None = None
    superficie_m2: Medida | None = None
    n_cortes: Conteo | None = None
    perforaciones: Conteo | None = None
    uniones: Conteo | None = None
    metros_soldadura: Medida | None = None
    cant_herrajes: Conteo | None = None
    anclajes: Conteo | None = None
    registro_completo: bool = False
    materiales: list[MaterialHistoricoIn] = Field(default_factory=list)
    registros_horas: list[HorasHistoricasIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def validar_item(self) -> Self:
        opciones = {
            "complejidad": COMPLEJIDAD,
            "proceso_soldadura": PROCESO_SOLDADURA,
            "tipo_cordon": TIPO_CORDON,
            "terminacion": TERMINACION,
        }
        for campo, permitidos in opciones.items():
            valor = getattr(self, campo)
            if valor is not None and valor not in permitidos:
                raise ValueError(f"{campo} debe ser uno de: {', '.join(permitidos)}")
        if any(valor not in TERCERIZADO for valor in self.tercerizado):
            raise ValueError(f"tercerizado solo admite: {', '.join(TERCERIZADO)}")
        if len({material.material_id for material in self.materiales}) != len(self.materiales):
            raise ValueError("El ítem tiene materiales repetidos")
        if self.registro_completo and not self.registros_horas:
            raise ValueError("Un ítem con registro completo debe incluir horas")
        return self


class CalculoHistoricoIn(EntradaHistorica):
    nombre: Nombre
    fecha: date
    referencia: Referencia | None = None
    origen: Literal["manual", "importado"] = "manual"
    distancia_km: Medida | None = None
    items: list[ItemHistoricoIn] = Field(min_length=1)


class CalculoHistoricoOut(BaseModel):
    id: int
    estado: Literal["terminado"] = "terminado"
    estimacion_retroactiva: Literal["generada", "pendiente"] = "pendiente"
    estimacion_id: int | None = None
