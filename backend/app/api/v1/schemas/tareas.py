from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.api.v1.schemas import texto
from app.domain.valores import RUBROS

Rubro = Literal[RUBROS]


class TareaIn(BaseModel):
    nombre: texto(60)
    rubro: Rubro


class TareaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    rubro: str
    activa: bool
