"""carga inicial de tipos de trabajo (HU03)

Los 16 tipos unificados con el equipo de IA (#41). Si ya existe uno con el mismo código o
nombre, se deja como está.

Revision ID: 7a1c3e9d2f40
Revises: c290b31624f2
Create Date: 2026-12-10 20:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7a1c3e9d2f40"
down_revision: str | Sequence[str] | None = "c290b31624f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS = {
    "porton": "Portón",
    "puerta": "Puerta",
    "reja": "Reja fija",
    "escalera": "Escalera",
    "baranda": "Baranda",
    "alero": "Alero",
    "pergola": "Pérgola",
    "columna": "Columna",
    "mesa": "Mesa",
    "parrilla": "Parrilla",
    "frente_parrillero": "Frente de parrillero",
    "chimenea": "Chimenea",
    "reguera": "Reguera",
    "rejilla": "Rejilla",
    "banco": "Banco",
    "varios": "Varios",
}


def upgrade() -> None:
    insertar = sa.text(
        "INSERT INTO tipo_trabajo (codigo, nombre, activo) VALUES (:codigo, :nombre, true)"
        " ON CONFLICT DO NOTHING"
    )
    for codigo, nombre in TIPOS.items():
        op.execute(insertar.bindparams(codigo=codigo, nombre=nombre))


def downgrade() -> None:
    # Solo borra los que ningún ítem usa.
    op.execute(
        sa.text(
            "DELETE FROM tipo_trabajo WHERE codigo IN :codigos"
            " AND NOT EXISTS (SELECT 1 FROM item WHERE item.tipo_trabajo_id = tipo_trabajo.id)"
        ).bindparams(sa.bindparam("codigos", list(TIPOS), expanding=True))
    )
