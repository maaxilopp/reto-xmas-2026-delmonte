"""Contraseñas (argon2) y tokens de sesión (JWT HS256)."""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import settings

_hasher = PasswordHash((Argon2Hasher(),))
# Se verifica contra este hash cuando la cédula no existe, para tardar lo mismo.
HASH_FALSO = _hasher.hash("contraseña-que-nadie-usa")
_MAX_INTEGER = 2**31 - 1  # el id entra en un INTEGER de Postgres


class TokenInvalido(Exception):
    """El token falta, está mal firmado, venció o no es del tipo pedido."""


def hashear_password(password: str) -> str:
    return _hasher.hash(password)


def verificar_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password, password_hash)
    except Exception:
        # Hash inválido (por ejemplo "!", usuario sin contraseña): cuenta como incorrecta.
        _hasher.verify(password, HASH_FALSO)
        return False


def crear_token(usuario_id: int, tipo: str, version: int = 0) -> str:
    """`tipo` es "acceso" o "refresh". `version` es el `token_version` del usuario (claim `tv`)."""
    duracion = (
        timedelta(hours=settings.jwt_acceso_horas)
        if tipo == "acceso"
        else timedelta(days=settings.jwt_refresh_dias)
    )
    datos = {
        "sub": str(usuario_id),
        "tipo": tipo,
        "tv": version,
        "exp": datetime.now(UTC) + duracion,
    }
    return jwt.encode(datos, settings.jwt_secreto, algorithm="HS256")


def leer_token(token: str, tipo: str) -> tuple[int, int | None]:
    """Devuelve (id del usuario, `tv` o None si el token no lo trae). TokenInvalido si falla."""
    try:
        datos = jwt.decode(
            token,
            settings.jwt_secreto,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "tipo"]},
        )
    except jwt.PyJWTError:
        raise TokenInvalido from None
    sub = datos["sub"]
    if (
        datos["tipo"] != tipo
        or not isinstance(sub, str)
        or not (sub.isascii() and sub.isdigit() and len(sub) <= 10)
        or not 0 < int(sub) <= _MAX_INTEGER
    ):
        raise TokenInvalido
    tv = datos.get("tv")
    return int(sub), tv if isinstance(tv, int) and not isinstance(tv, bool) else None
