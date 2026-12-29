"""Categoría del archivo de un cálculo: adjunto o foto_obra."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261216_01"
down_revision: str | Sequence[str] | None = "20261214_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "archivo",
        sa.Column("categoria", sa.String(20), server_default="adjunto", nullable=False),
    )
    op.create_check_constraint(
        "categoria_valido", "archivo", "categoria IN ('adjunto', 'foto_obra')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_archivo_categoria_valido"), "archivo", type_="check")
    op.drop_column("archivo", "categoria")
