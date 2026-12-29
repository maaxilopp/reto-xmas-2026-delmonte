from pydantic import BaseModel, ConfigDict

from app.api.v1.schemas import texto


class RolIn(BaseModel):
    nombre: texto(40)


class RolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    activo: bool
