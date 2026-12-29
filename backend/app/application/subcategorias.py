"""Subcategorías de un tipo de trabajo (portón → corredizo, batiente…)."""

from app.application.errores import Conflicto, NoEncontrado


def _validar_tipo(repo, tipo_id: int) -> None:
    if not repo.tipo_existe(tipo_id):
        raise NoEncontrado(f"No existe el tipo de trabajo {tipo_id}")


def listar_subcategorias(repo, tipo_id: int):
    _validar_tipo(repo, tipo_id)
    return repo.listar(tipo_id)


def crear_subcategoria(repo, tipo_id: int, nombre: str):
    _validar_tipo(repo, tipo_id)
    if repo.obtener_por_nombre(tipo_id, nombre) is not None:
        raise Conflicto(f"Ya existe la subcategoría '{nombre}' en ese tipo de trabajo")
    sub = repo.nueva(tipo_id, nombre)
    repo.guardar()
    return sub


def eliminar_subcategoria(repo, tipo_id: int, id: int) -> None:
    _validar_tipo(repo, tipo_id)
    sub = repo.obtener(tipo_id, id)
    if sub is None:
        raise NoEncontrado(f"No existe la subcategoría {id} en el tipo {tipo_id}")
    # Cuando un ítem pueda referenciarla: 409 si está en uso (ticket aparte).
    repo.eliminar(sub)
    repo.guardar()
