from pydantic import BaseModel, Field, model_validator


class LoginIn(BaseModel):
    cedula: str = Field(max_length=40)
    password: str = Field(min_length=1, max_length=128)


class CambiarPasswordIn(BaseModel):
    password_actual: str = Field(min_length=1, max_length=128)
    # Mismos límites que app/crear_usuario.py.
    password_nueva: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def _distinta_de_la_actual(self):
        if self.password_nueva == self.password_actual:
            raise ValueError("La contraseña nueva tiene que ser distinta de la actual")
        return self


class RefreshIn(BaseModel):
    refresh_token: str = Field(max_length=2000)


class UsuarioOut(BaseModel):
    id: int
    nombre: str
    cedula: str
    es_admin: bool
    debe_cambiar_password: bool

    model_config = {"from_attributes": True}


class LoginOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


class RefreshOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
