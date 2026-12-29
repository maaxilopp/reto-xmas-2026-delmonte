from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Nombre = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]+$"),
]
Codigo = Annotated[str, StringConstraints(max_length=30, pattern=r"^[a-z][a-z0-9_]*$")]


class TipoTrabajoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: Codigo
    nombre: Nombre


class TipoTrabajoModificarIn(BaseModel):
    """El código no se cambia: lo referencian las reglas de tiempo."""

    model_config = ConfigDict(extra="forbid")

    nombre: Nombre
    activo: bool | None = None  # sin dato, queda como está


class SubcategoriaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Nombre


class SubcategoriaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class TipoTrabajoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    activo: bool
    subcategorias: list[SubcategoriaOut] = []
