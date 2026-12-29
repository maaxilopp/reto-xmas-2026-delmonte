"""Modelos SQLAlchemy según el MER (doc del reto, sección 6). Alembic los ve desde acá."""

from app.infrastructure.db.models.archivo import Archivo, Procesamiento
from app.infrastructure.db.models.calculo import Calculo, Item, Lleva, RegistroHoras, Usuario
from app.infrastructure.db.models.catalogo import (
    Material,
    Parametro,
    ReglaTiempo,
    Rol,
    Subcategoria,
    Tarea,
    TipoTrabajo,
)
from app.infrastructure.db.models.estimacion import (
    AjusteHoras,
    DetalleEstimacion,
    Estimacion,
    Referencia,
)

__all__ = [
    "AjusteHoras",
    "Archivo",
    "Calculo",
    "DetalleEstimacion",
    "Estimacion",
    "Item",
    "Lleva",
    "Material",
    "Parametro",
    "Procesamiento",
    "Referencia",
    "RegistroHoras",
    "ReglaTiempo",
    "Rol",
    "Tarea",
    "Subcategoria",
    "TipoTrabajo",
    "Usuario",
]
