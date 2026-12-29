from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.db.base import Base
from app.infrastructure.db.models.calculo import RegistroHoras
from app.infrastructure.db.repositorios.procesamientos import RepositorioProcesamientosSQL


def test_crear_registro_horas_asigna_nro_correlativo_por_item():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[RegistroHoras.__table__])
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        repo = RepositorioProcesamientosSQL(db)
        primero = repo.crear_registro_horas(
            item_id=1,
            tarea_id=None,
            rol_id=None,
            horas=Decimal("2.50"),
            fecha=date(2026, 12, 13),
            notas=None,
        )
        segundo = repo.crear_registro_horas(
            item_id=1,
            tarea_id=None,
            rol_id=None,
            horas=Decimal("1.00"),
            fecha=date(2026, 12, 14),
            notas="otra jornada",
        )
        otro_item = repo.crear_registro_horas(
            item_id=2,
            tarea_id=None,
            rol_id=None,
            horas=Decimal("3.00"),
            fecha=date(2026, 12, 13),
            notas=None,
        )
        db.commit()

    assert primero.nro_registro == 1
    assert segundo.nro_registro == 2
    assert otro_item.nro_registro == 1
    assert primero.fuente == "audio"
    assert primero.horas == Decimal("2.50")
