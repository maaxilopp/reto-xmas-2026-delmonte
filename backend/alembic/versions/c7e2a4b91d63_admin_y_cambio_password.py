"""Agregar atributos de administracion y cambio de contrasena a usuarios."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7e2a4b91d63"
down_revision: str | Sequence[str] | None = "f2b6c1d9a047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "usuario",
        sa.Column("es_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "usuario",
        sa.Column("debe_cambiar_password", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("usuario", "debe_cambiar_password")
    op.drop_column("usuario", "es_admin")
