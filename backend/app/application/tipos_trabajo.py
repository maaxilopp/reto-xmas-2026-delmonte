"""HU03: ABM de tipos de trabajo (porton, escalera, baranda…).

El código no se modifica: lo usan las condiciones de las reglas y las características por tipo.
Desactivar lo saca de las listas; eliminar solo se permite si ningún ítem lo usa.
"""

from app.application.errores import Conflicto, NoEncontrado


def obtener_tipo(repo, id: int):
    tipo = repo.obtener(id)
    if tipo is None:
        raise NoEncontrado(f"No existe el tipo de trabajo {id}")
    return tipo


def _validar_nombre_libre(repo, nombre: str, id: int | None = None) -> None:
    otro = repo.obtener_por_nombre(nombre)
    if otro is not None and otro.id != id:
        raise Conflicto(f"Ya existe un tipo de trabajo llamado '{nombre}'")


def crear_tipo(repo, codigo: str, nombre: str):
    if repo.obtener_por_codigo(codigo) is not None:
        raise Conflicto(f"Ya existe un tipo de trabajo con código '{codigo}'")
    _validar_nombre_libre(repo, nombre)
    tipo = repo.nuevo(codigo, nombre)
    repo.guardar()
    return tipo


def modificar_tipo(repo, id: int, nombre: str, activo: bool | None = None):
    tipo = obtener_tipo(repo, id)
    _validar_nombre_libre(repo, nombre, id)
    tipo.nombre = nombre
    if activo is not None:
        tipo.activo = activo
    repo.guardar()
    return tipo


def desactivar_tipo(repo, id: int):
    tipo = obtener_tipo(repo, id)
    tipo.activo = False
    repo.guardar()
    return tipo


def eliminar_tipo(repo, id: int) -> None:
    tipo = obtener_tipo(repo, id)
    if repo.en_uso(id):
        raise Conflicto("El tipo de trabajo está en cálculos existentes: desactivarlo en su lugar")
    repo.eliminar(tipo)
    repo.guardar()
