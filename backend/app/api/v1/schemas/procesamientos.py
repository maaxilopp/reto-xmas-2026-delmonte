from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

IdPositivo = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
Horas = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]


def _sin_nul(v: str) -> str:
    if "\x00" in v:
        raise ValueError("No se permiten caracteres NUL")
    return v


TextoTranscripcion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=5000),
    AfterValidator(_sin_nul),
]


Notas = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=500), AfterValidator(_sin_nul)
]


class ProcesamientoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    calculo_id: int | None
    archivo_id: int | None
    tipo: str
    estado: str
    resultado: dict[str, Any] | None
    error: str | None
    creado_en: datetime
    terminado_en: datetime | None


class ProcesamientoEditarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texto: TextoTranscripcion


class ProcesamientoCrearIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calculo_id: IdPositivo
    texto: TextoTranscripcion


class ConfirmarHorasIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: IdPositivo
    horas: Horas
    fecha: date
    tarea_id: IdPositivo | None = None
    rol_id: IdPositivo | None = None
    notas: Notas | None = None


class RegistroHorasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: int
    nro_registro: int
    tarea_id: int | None
    rol_id: int | None
    horas: Decimal
    fecha: date
    fuente: str
    notas: str | None


class ConfirmacionOut(BaseModel):
    procesamiento: ProcesamientoOut
    registro: RegistroHorasOut
