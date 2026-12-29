from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class DetalleOut(BaseModel):
    item_id: int
    tarea_id: int
    rol_id: int
    horas_reglas: Decimal
    horas_sugeridas: Decimal
    horas_min: Decimal | None
    horas_max: Decimal | None
    metodo: str
    regla_id: int | None = None
    explicacion: dict | None = None


class HorasPorRolOut(BaseModel):
    rol_id: int
    rol: str
    horas: Decimal


class EstimacionOut(BaseModel):
    id: int
    calculo_id: int
    tipo: str
    version_reglas: str
    metodo: str
    confianza: str
    margen_error_pct: Decimal
    total_horas: Decimal
    horas_min: Decimal | None
    horas_max: Decimal | None
    aviso: str | None
    horas_por_rol: list[HorasPorRolOut]
    detalles: list[DetalleOut]
    creado_en: datetime
