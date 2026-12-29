from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class DesvioOut(BaseModel):
    horas_estimadas: Decimal
    horas_reales: Decimal
    desvio_horas: Decimal
    desvio_pct: Decimal | None


class DesvioRolOut(DesvioOut):
    rol_id: int | None
    rol: str


class DesvioItemOut(DesvioOut):
    item_id: int
    nro_item: int
    nombre: str
    por_rol: list[DesvioRolOut]


class CierreOut(BaseModel):
    calculo_id: int
    estado: str
    estimacion_id: int
    total: DesvioOut
    items: list[DesvioItemOut]
    # "pendiente": Core caído o sin detalle; se reintenta en /calculos/historicos/{id}/estimar
    estimacion_retroactiva: Literal["generada", "pendiente"] = "pendiente"
    estimacion_retroactiva_id: int | None = None
