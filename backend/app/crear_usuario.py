"""Crea un usuario o le cambia la contraseña. Pide los datos por teclado.

    npm run usuario

La contraseña nunca se recibe como argumento: queda en el historial del shell.
"""

from getpass import getpass

from sqlalchemy.orm import Session

from app.core.seguridad import hashear_password
from app.domain.cedula import normalizar_cedula
from app.infrastructure.db.models import Usuario
from app.infrastructure.db.repositorios.usuarios import UsuarioRepositorio
from app.infrastructure.db.session import SessionLocal

MIN_PASSWORD = 8
MAX_PASSWORD = 128  # el login no acepta más


def guardar_usuario(
    db: Session, cedula: str, nombre: str, password: str, es_admin: bool = False
) -> bool:
    """Crea el usuario, o si la cédula existe le cambia la contraseña y lo reactiva.
    Devuelve True si lo creó."""
    usuario = UsuarioRepositorio(db).obtener_por_cedula(cedula)
    creado = usuario is None
    if usuario is None:
        usuario = Usuario(cedula=cedula, nombre=nombre, es_admin=es_admin)
        db.add(usuario)
    usuario.password_hash = hashear_password(password)
    usuario.activo = True
    db.commit()
    return creado


def main() -> None:
    try:
        cedula = normalizar_cedula(input("Cédula: "))
    except ValueError as e:
        raise SystemExit(f"Error: {e}") from None
    with SessionLocal() as db:
        existe = UsuarioRepositorio(db).obtener_por_cedula(cedula) is not None
        nombre = "" if existe else input("Nombre: ").strip()
        if not existe and not 0 < len(nombre) <= 80:
            raise SystemExit("Error: el nombre tiene que tener entre 1 y 80 caracteres")
        es_admin = not existe and input("¿Es administrador? (s/N): ").strip().lower() == "s"
        password = getpass("Contraseña: ")
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise SystemExit(
                f"Error: la contraseña tiene que tener {MIN_PASSWORD} a {MAX_PASSWORD} caracteres"
            )
        if getpass("Repetí la contraseña: ") != password:
            raise SystemExit("Error: las contraseñas no coinciden")
        creado = guardar_usuario(db, cedula, nombre, password, es_admin)
    if creado:
        print("Usuario creado.")
    else:
        print("Ya existía un usuario con esa cédula: se cambió la contraseña y quedó activo.")


if __name__ == "__main__":
    main()
