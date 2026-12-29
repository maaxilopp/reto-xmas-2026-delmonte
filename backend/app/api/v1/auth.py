from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.api.v1.dependencias import UsuarioActual
from app.api.v1.schemas.auth import (
    CambiarPasswordIn,
    LoginIn,
    LoginOut,
    RefreshIn,
    RefreshOut,
    UsuarioOut,
)
from app.application import auth
from app.infrastructure.db.session import get_db


class RutaSinEco(APIRoute):
    """El 422 de FastAPI devuelve el `input`: acá sería la contraseña. Se saca de la respuesta."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request):
            try:
                return await original(request)
            except RequestValidationError as e:
                errores = [
                    {k: v for k, v in e_.items() if k in ("type", "loc", "msg")}
                    for e_ in e.errors()
                ]
                return JSONResponse({"detail": errores}, status_code=422)

        return handler


router = APIRouter(prefix="/auth", tags=["auth"], route_class=RutaSinEco)

DbDep = Annotated[Session, Depends(get_db)]


def _demasiados_intentos(e: auth.DemasiadosIntentos) -> HTTPException:
    return HTTPException(
        429,
        "Demasiados intentos, probá de nuevo en un rato",
        headers={"Retry-After": str(e.segundos)},
    )


@router.post("/login", response_model=LoginOut)
def login(datos: LoginIn, db: DbDep):
    try:
        usuario, acceso, refresh = auth.iniciar_sesion(db, datos.cedula, datos.password)
    except auth.CredencialesInvalidas:
        raise HTTPException(401, "Cédula o contraseña incorrectas") from None
    except auth.UsuarioInactivo:
        raise HTTPException(403, "El usuario está inactivo") from None
    except auth.DemasiadosIntentos as e:
        raise _demasiados_intentos(e) from None
    return LoginOut(access_token=acceso, refresh_token=refresh, usuario=usuario)


@router.get("/me", response_model=UsuarioOut)
def me(usuario: UsuarioActual):
    return usuario


@router.post("/logout", status_code=204)
def logout(usuario: UsuarioActual, db: DbDep) -> Response:
    """Cierra todas las sesiones: los refresh tokens emitidos dejan de servir."""
    auth.cerrar_sesiones(db, usuario)
    return Response(status_code=204)


@router.post("/cambiar-password", status_code=204)
def cambiar_password(datos: CambiarPasswordIn, usuario: UsuarioActual, db: DbDep) -> Response:
    """Cambia la contraseña propia."""
    try:
        auth.cambiar_password(db, usuario, datos.password_actual, datos.password_nueva)
    except auth.CredencialesInvalidas:
        raise HTTPException(401, "La contraseña actual es incorrecta") from None
    except auth.DemasiadosIntentos as e:
        raise _demasiados_intentos(e) from None
    return Response(status_code=204)


@router.post("/refresh", response_model=RefreshOut)
def refresh(datos: RefreshIn, db: DbDep):
    try:
        return RefreshOut(access_token=auth.renovar(db, datos.refresh_token))
    except auth.SesionInvalida:
        raise HTTPException(
            401, "Sesión inválida o vencida", headers={"WWW-Authenticate": "Bearer"}
        ) from None
