from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

ID = Annotated[int, Field(gt=0, le=2_147_483_647)]
# NUMERIC(10,2) en la base: 8 enteros + 2 decimales. Los jornales se multiplican por 9.
Horas = Annotated[Decimal, Field(gt=Decimal("0"), max_digits=10, decimal_places=2)]
Jornales = Annotated[Decimal, Field(gt=Decimal("0"), max_digits=9, decimal_places=2)]


def _sin_nul(v: str | None) -> str | None:
    if v is not None and "\x00" in v:
        raise ValueError("No se permiten caracteres NUL")
    return v


Notas = Annotated[str, Field(max_length=2000), AfterValidator(_sin_nul)]


class RegistroHorasIn(BaseModel):
    """Alta de un registro de horas reales.

    La cantidad se indica en horas (`horas`) o en jornales (`jornales`), pero no ambos.
    1 jornal = 9 horas.
    """

    rol_id: ID | None = None
    tarea_id: ID | None = None
    horas: Horas | None = None
    jornales: Jornales | None = None
    fecha: date
    fuente: Literal["manual", "audio"] = "manual"
    es_medido: bool = True
    notas: Notas | None = None

    @model_validator(mode="after")
    def _exactamente_una_cantidad(self) -> "RegistroHorasIn":
        if (self.horas is None) == (self.jornales is None):
            raise ValueError("Indicá exactamente una cantidad: 'horas' o 'jornales'")
        return self


class RegistroHorasUpdate(BaseModel):
    """Modificación parcial de un registro de horas reales."""

    rol_id: ID | None = None
    tarea_id: ID | None = None
    horas: Horas | None = None
    jornales: Jornales | None = None
    fecha: date | None = None
    fuente: Literal["manual", "audio"] | None = None
    es_medido: bool | None = None
    notas: Notas | None = None

    @model_validator(mode="after")
    def _no_horas_y_jornales_juntos(self) -> "RegistroHorasUpdate":
        if self.horas is not None and self.jornales is not None:
            raise ValueError("Indicá 'horas' o 'jornales', no ambos")
        return self


class RegistroHorasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: int
    nro_registro: int
    tarea_id: int | None
    rol_id: int | None
    horas: Decimal
    fecha: date
    fuente: str
    es_medido: bool
    notas: str | None


class RegistrosPaginadosOut(BaseModel):
    items: list[RegistroHorasOut]
    total: int
    page: int
    size: int
