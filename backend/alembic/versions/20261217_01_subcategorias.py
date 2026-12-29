"""Subcategorías de tipo de trabajo (portón → corredizo, batiente…)."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261217_01"
down_revision: str | Sequence[str] | None = "20261216_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "subcategoria",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tipo_trabajo_id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=80), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tipo_trabajo_id"],
            ["tipo_trabajo.id"],
            name=op.f("fk_subcategoria_tipo_trabajo_id_tipo_trabajo"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subcategoria")),
    )
    op.create_index(
        "uq_subcategoria_tipo_nombre",
        "subcategoria",
        ["tipo_trabajo_id", sa.literal_column("lower(nombre)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_subcategoria_tipo_nombre", table_name="subcategoria")
    op.drop_table("subcategoria")
