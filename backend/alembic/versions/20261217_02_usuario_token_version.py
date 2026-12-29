"""Versión de tokens del usuario: el logout la incrementa y los refresh viejos dejan de servir."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261217_02"
down_revision: str | Sequence[str] | None = "20261217_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "usuario",
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("usuario", "token_version")
