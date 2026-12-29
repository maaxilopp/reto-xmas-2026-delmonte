from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Nombres fijos para índices y constraints, así las migraciones autogeneradas son estables.
NOMBRES = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base de los modelos SQLAlchemy. Los modelos se registran en `models/__init__.py`."""

    metadata = MetaData(naming_convention=NOMBRES)
