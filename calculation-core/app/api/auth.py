from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

_esquema = HTTPBearer(auto_error=False)
_NO_AUTORIZADO = HTTPException(
    status_code=401,
    detail="Sesión inválida o vencida",
    headers={"WWW-Authenticate": "Bearer"},
)


def requerir_token(
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(_esquema)],
) -> int:
    """Valida el JWT de acceso que emite el backend (HS256, mismo JWT_SECRETO). Devuelve el sub."""
    if not settings.jwt_secreto:
        # Sin secreto no se puede validar nada: se rechaza todo en vez de dejar pasar.
        raise HTTPException(status_code=503, detail="JWT_SECRETO sin configurar")
    if credenciales is None:
        raise _NO_AUTORIZADO
    try:
        payload = jwt.decode(
            credenciales.credentials,
            settings.jwt_secreto,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "tipo"]},
        )
    except jwt.PyJWTError:
        raise _NO_AUTORIZADO from None
    sub = payload["sub"]
    # Mismo criterio que leer_token del backend.
    if (
        payload["tipo"] != "acceso"
        or not isinstance(sub, str)
        or len(sub) > 10
        or not (sub.isascii() and sub.isdigit())
        or not 0 < int(sub) <= 2147483647
    ):
        raise _NO_AUTORIZADO
    return int(sub)
