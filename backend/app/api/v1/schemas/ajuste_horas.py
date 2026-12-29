from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Horas = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Motivo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$"),
]


class AjusteDetalleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
    horas: Horas


class AjusteHorasIn(BaseModel):
    """Ajuste del total del cálculo (`total_horas`), de sus detalles, o de ambos."""

    model_config = ConfigDict(extra="forbid")

    motivo: Motivo
    total_horas: Horas | None = None
    detalles: list[AjusteDetalleIn] = []

    @model_validator(mode="after")
    def _algo_que_ajustar(self):
        if self.total_horas is None and not self.detalles:
            raise ValueError("Indicar total_horas o al menos un detalle")
        ids = [d.id for d in self.detalles]
        if len(ids) != len(set(ids)):
            raise ValueError("Un detalle aparece repetido")
        return self


class DetalleAjustadoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    tarea_id: int
    rol_id: int
    horas_sugeridas: Decimal
    horas_ajustadas: Decimal | None
    motivo_ajuste: str | None


class EstimacionAjustadaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    calculo_id: int
    total_horas: Decimal
    horas_ajustadas: Decimal | None
    motivo_ajuste: str | None
    detalles: list[DetalleAjustadoOut]
