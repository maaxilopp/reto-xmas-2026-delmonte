from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.schemas import texto
from app.domain.valores import FAMILIA_MATERIAL

Familia = Literal[*FAMILIA_MATERIAL]
Unidad = Literal["barra", "unidad", "m²", "kg"]
# NUMERIC(10,2): hasta 99.999.999,99. Más que eso la base daría 500.
Medida = Annotated[Decimal, Field(ge=0, lt=10**8, allow_inf_nan=False)]
# NUMERIC(14,2), en pesos uruguayos por `unidad` del material (barra, unidad, m² o kg).
Precio = Annotated[
    Decimal,
    Field(
        ge=0,
        max_digits=14,
        decimal_places=2,
        allow_inf_nan=False,
        description="Pesos uruguayos por unidad del material",
    ),
]


class MaterialIn(BaseModel):
    """Alta y edición de un material. El precio es opcional."""

    nombre: texto(120)
    familia: Familia
    subfamilia: texto(40) | None = None
    unidad: Unidad
    largo_barra_m: Medida | None = None
    peso_kg_m: Medida | None = None
    hueco: bool | None = None
    precio: Precio | None = None


class MaterialOut(BaseModel):
    """Ficha del material. `precio` en pesos uruguayos por `unidad`, null si no se cargó."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    familia: str
    subfamilia: str | None
    unidad: str
    largo_barra_m: Decimal | None
    peso_kg_m: Decimal | None
    hueco: bool | None
    precio: Decimal | None


class MaterialesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[MaterialOut]
    total: int
    page: int
    size: int
