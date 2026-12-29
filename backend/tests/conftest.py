import pytest
from fastapi.testclient import TestClient
from sqlalchemy import CheckConstraint, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.dependencias import get_current_user
from app.infrastructure.db.models import Rol, Tarea, Usuario
from app.infrastructure.db.session import get_db
from app.main import app


@pytest.fixture
def sesiones():
    """SQLite en memoria, misma config de sesión que producción."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    # Tablas usadas por estos tests; regla_tiempo y otras usan CHECK de Postgres no disponible aquí.
    for modelo in (Rol, Tarea, Usuario):
        modelo.__table__.create(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def client(sesiones):
    def _get_db():
        with sesiones() as db:
            yield db

    app.dependency_overrides[get_db] = _get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def usuario_de_prueba() -> Usuario:
    return Usuario(id=1, nombre="Prueba", cedula="12345672")


@pytest.fixture(autouse=True)
def _sesion_de_prueba(request):
    """Los tests corren con un usuario logueado (id=1). `sin_sesion` lo desactiva."""
    if request.node.get_closest_marker("sin_sesion"):
        yield
        return
    app.dependency_overrides[get_current_user] = usuario_de_prueba
    yield
    # Otros tests hacen .clear(): no falla si ya no está.
    app.dependency_overrides.pop(get_current_user, None)


@compiles(CheckConstraint, "sqlite")
def _sin_check_de_postgres(elemento, compilador, **kw):
    """El CHECK de la cédula usa `~` (Postgres): en las tablas SQLite de los tests se omite."""
    if str(elemento.name).endswith("cedula_formato"):
        return None
    return compilador.visit_check_constraint(elemento, **kw)
