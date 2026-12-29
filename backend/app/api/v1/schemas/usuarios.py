from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.api.v1.schemas import texto
from app.domain.cedula import normalizar_cedula


class UsuarioIn(BaseModel):
    cedula: str = Field(min_length=1, max_length=40)
    nombre: texto(80)

    @field_validator("cedula")
    @classmethod
    def validar_cedula(cls, valor: str) -> str:
        return normalizar_cedula(valor)


class UsuarioActivoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activo: StrictBool


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    cedula: str
    activo: bool
    es_admin: bool


class UsuarioConPasswordOut(UsuarioOut):
    password_temporal: str


class UsuariosPaginaOut(BaseModel):
    items: list[UsuarioOut]
    total: int
    page: int
    size: int
