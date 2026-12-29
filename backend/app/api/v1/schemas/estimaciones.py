from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class HorasPorRolOut(BaseModel):
    oficial: Decimal = Decimal("0.00")
    medio_oficial: Decimal = Decimal("0.00")
    peon: Decimal = Decimal("0.00")


class GenerarResumenIn(BaseModel):
    confianza_ia: Literal["alta", "media", "baja"] | None = None


class ResumenEstimacionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    estimacion_id: int
    calculo_id: int
    metodo: str
    confianza: str
    total_horas: Decimal
    horas_por_rol: HorasPorRolOut
    horas_min: Decimal | None = None
    horas_max: Decimal | None = None
