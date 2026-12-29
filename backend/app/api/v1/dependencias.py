"""Dependencias compartidas por los endpoints."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.application import auth
from app.infrastructure.db.models import Usuario
from app.infrastructure.db.session import get_db

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> Usuario:
    """Usuario de la sesión. 401 si el token falta, no sirve, venció o el usuario está inactivo."""
    try:
        if credenciales is None:
            raise auth.SesionInvalida
        return auth.usuario_de_token(db, credenciales.credentials)
    except auth.SesionInvalida:
        raise HTTPException(
            401, "Sesión inválida o vencida", headers={"WWW-Authenticate": "Bearer"}
        ) from None


UsuarioActual = Annotated[Usuario, Depends(get_current_user)]


def require_admin(usuario: UsuarioActual) -> Usuario:
    """Restringe el endpoint a la cuenta administradora."""
    if not usuario.es_admin:
        raise HTTPException(403, "Solo el administrador puede hacer esto")
    return usuario


AdministradorActual = Annotated[Usuario, Depends(require_admin)]


def token_de_acceso(
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """El JWT del request (ya validado por get_current_user), para reenviarlo al Core."""
    if credenciales is None:
        raise HTTPException(
            401, "Sesión inválida o vencida", headers={"WWW-Authenticate": "Bearer"}
        )
    return credenciales.credentials
