"""ABM de roles de trabajo (oficial, medio oficial, peón).

Desactivar no borra: el rol queda para los registros viejos.
"""

from app.application.errores import Conflicto, NoEncontrado


def obtener_rol(repo, id: int):
    rol = repo.obtener(id)
    if rol is None:
        raise NoEncontrado(f"No existe el rol {id}")
    return rol


def _validar_nombre_libre(repo, nombre: str, id: int | None = None) -> None:
    otro = repo.obtener_por_nombre(nombre)
    if otro is not None and otro.id != id:
        raise Conflicto(f"Ya existe un rol llamado '{nombre}'")


def crear_rol(repo, nombre: str):
    _validar_nombre_libre(repo, nombre)
    rol = repo.nuevo(nombre)
    repo.guardar()
    return rol


def modificar_rol(repo, id: int, nombre: str):
    rol = obtener_rol(repo, id)
    _validar_nombre_libre(repo, nombre, id)
    rol.nombre = nombre
    repo.guardar()
    return rol


def desactivar_rol(repo, id: int):
    rol = obtener_rol(repo, id)
    rol.activo = False
    repo.guardar()
    return rol
