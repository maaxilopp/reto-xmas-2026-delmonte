"""ABM de tareas de mano de obra. Cada tarea pertenece a un rubro.

Desactivar no borra: la tarea queda para las reglas y estimaciones que ya la usaron.
"""

from app.application.errores import Conflicto, NoEncontrado


def obtener_tarea(repo, id: int):
    tarea = repo.obtener(id)
    if tarea is None:
        raise NoEncontrado(f"No existe la tarea {id}")
    return tarea


def _validar_nombre_libre(repo, nombre: str, id: int | None = None) -> None:
    otra = repo.obtener_por_nombre(nombre)
    if otra is not None and otra.id != id:
        raise Conflicto(f"Ya existe una tarea llamada '{nombre}'")


def crear_tarea(repo, nombre: str, rubro: str):
    _validar_nombre_libre(repo, nombre)
    tarea = repo.nueva(nombre, rubro)
    repo.guardar()
    return tarea


def modificar_tarea(repo, id: int, nombre: str, rubro: str):
    tarea = obtener_tarea(repo, id)
    _validar_nombre_libre(repo, nombre, id)
    tarea.nombre = nombre
    tarea.rubro = rubro
    repo.guardar()
    return tarea


def desactivar_tarea(repo, id: int):
    tarea = obtener_tarea(repo, id)
    tarea.activa = False
    repo.guardar()
    return tarea
