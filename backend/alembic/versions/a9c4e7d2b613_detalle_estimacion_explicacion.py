"""detalle_estimacion.explicacion: T, Q, C, F y condición de cada tarea calculada

Nullable: los detalles anteriores no la tienen.

Revision ID: a9c4e7d2b613
Revises: 20261210_02
Create Date: 2026-12-13 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a9c4e7d2b613"
down_revision: str | Sequence[str] | None = "20261210_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "detalle_estimacion",
        sa.Column("explicacion", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("detalle_estimacion", "explicacion")
