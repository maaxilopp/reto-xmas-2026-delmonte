import math
from threading import Lock
from time import monotonic

from sqlalchemy.orm import Session

from app.core.seguridad import (
    HASH_FALSO,
    TokenInvalido,
    crear_token,
    hashear_password,
    leer_token,
    verificar_password,
)
from app.domain.cedula import normalizar_cedula
from app.infrastructure.db.models import Usuario
from app.infrastructure.db.repositorios.usuarios import UsuarioRepositorio

MAX_FALLOS = 5
VENTANA_SEGUNDOS = 60

# ponytail: los intentos fallidos viven en la memoria del proceso: valen para un solo proceso.
# Con varios hay que guardarlos en la base o en Redis. Cédula normalizada -> (fallos, inicio).
_fallos: dict[str, tuple[int, float]] = {}
_lock = Lock()  # los endpoints sync corren en threads


class CredencialesInvalidas(Exception):
    """Cédula o contraseña incorrectas (no se dice cuál)."""


class UsuarioInactivo(Exception):
    pass


class SesionInvalida(Exception):
    """El token no sirve o su usuario ya no existe o está inactivo."""


class DemasiadosIntentos(Exception):
    def __init__(self, segundos: int):
        self.segundos = segundos


def _contar_intento(cedula: str) -> None:
    """Se cuenta antes de verificar: si no, muchos pedidos a la vez pasan el límite."""
    with _lock:
        ahora = monotonic()
        for c in [c for c, (_, inicio) in _fallos.items() if ahora - inicio >= VENTANA_SEGUNDOS]:
            del _fallos[c]  # así el diccionario no crece sin límite
        cantidad, inicio = _fallos.get(cedula, (0, ahora))
        if cantidad >= MAX_FALLOS:
            raise DemasiadosIntentos(max(1, math.ceil(inicio + VENTANA_SEGUNDOS - ahora)))
        _fallos[cedula] = (cantidad + 1, inicio)


def limpiar_intentos_fallidos(cedula: str) -> None:
    """Quita el bloqueo temporal de una cédula después de restablecer su clave."""
    with _lock:
        _fallos.pop(cedula, None)


def iniciar_sesion(db: Session, cedula: str, password: str) -> tuple[Usuario, str, str]:
    """Devuelve (usuario, token de acceso, token de refresh)."""
    try:
        cedula = normalizar_cedula(cedula)
    except ValueError:
        raise CredencialesInvalidas from None  # mal formada: ni se toca la base
    _contar_intento(cedula)
    usuario = UsuarioRepositorio(db).obtener_por_cedula(cedula)
    # Si no existe se verifica igual contra un hash falso, para tardar lo mismo.
    correcta = verificar_password(password, usuario.password_hash if usuario else HASH_FALSO)
    if usuario is None or not correcta:
        raise CredencialesInvalidas
    with _lock:
        _fallos.pop(cedula, None)
    if not usuario.activo:
        raise UsuarioInactivo
    return (
        usuario,
        crear_token(usuario.id, "acceso", usuario.token_version),
        crear_token(usuario.id, "refresh", usuario.token_version),
    )


def usuario_de_token(db: Session, token: str, tipo: str = "acceso") -> Usuario:
    """Busca al usuario en la base cada vez: si lo desactivaron, el token deja de servir.

    Los refresh además tienen que traer el `tv` vigente: el logout lo incrementa.
    # ponytail: los de acceso no se chequean (vencen solos); si hace falta, validar tv acá también.
    """
    try:
        usuario_id, tv = leer_token(token, tipo)
    except TokenInvalido:
        raise SesionInvalida from None
    usuario = UsuarioRepositorio(db).obtener(usuario_id)
    if usuario is None or not usuario.activo:
        raise SesionInvalida
    if tipo == "refresh" and tv != usuario.token_version:
        raise SesionInvalida
    return usuario


def cerrar_sesiones(db: Session, usuario: Usuario) -> None:
    """Invalida todos los refresh tokens del usuario."""
    usuario.token_version += 1
    db.commit()


def cambiar_password(db: Session, usuario: Usuario, actual: str, nueva: str) -> None:
    """Cambia la contraseña propia.

    Los intentos con la actual incorrecta cuentan igual que en el login: si no, este endpoint
    serviría para adivinarla sin límite.
    """
    _contar_intento(usuario.cedula)
    if not verificar_password(actual, usuario.password_hash):
        raise CredencialesInvalidas
    limpiar_intentos_fallidos(usuario.cedula)
    usuario.password_hash = hashear_password(nueva)
    usuario.debe_cambiar_password = False
    usuario.token_version += 1  # cierra las otras sesiones
    db.commit()


def renovar(db: Session, refresh_token: str) -> str:
    """Devuelve un token de acceso nuevo."""
    usuario = usuario_de_token(db, refresh_token, "refresh")
    return crear_token(usuario.id, "acceso", usuario.token_version)
