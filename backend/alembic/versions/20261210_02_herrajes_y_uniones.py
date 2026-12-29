"""herrajes por subfamilia y marca de uniones manuales (#13)

`herrajes_por_subfamilia` guarda cuántos herrajes del ítem hay de cada subfamilia (se deriva de
los materiales). `uniones_manual` marca las uniones cargadas a mano, que no se recalculan.

Revision ID: 20261210_02
Revises: 20261210_01
Create Date: 2026-12-10 22:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261210_02"
down_revision: str | Sequence[str] | None = "20261210_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "item",
        sa.Column(
            "herrajes_por_subfamilia",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    # Los ítems que ya tienen uniones las cargó una persona: no se pisan al agregar materiales.
    op.add_column(
        "item",
        sa.Column("uniones_manual", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute("UPDATE item SET uniones_manual = true WHERE uniones IS NOT NULL")


def downgrade() -> None:
    op.drop_column("item", "uniones_manual")
    op.drop_column("item", "herrajes_por_subfamilia")
