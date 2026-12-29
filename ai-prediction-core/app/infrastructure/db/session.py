from collections.abc import Iterator
from functools import cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


class BaseNoConfigurada(RuntimeError):
    """Falta DATABASE_URL (en local va en el .env)."""


@cache
def _sesiones() -> sessionmaker[Session]:
    # Se crea en el primer uso: sin DATABASE_URL el servicio arranca igual y los tests no la piden.
    if not settings.database_url:
        raise BaseNoConfigurada("DATABASE_URL no está configurada")
    engine: Engine = create_engine(settings.database_url, pool_pre_ping=True)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def nueva_sesion() -> Session:
    """Sesión nueva; usarla con `with`. Falla con `BaseNoConfigurada` si no hay DATABASE_URL."""
    return _sesiones()()


def get_db() -> Iterator[Session]:
    with nueva_sesion() as db:
        yield db
