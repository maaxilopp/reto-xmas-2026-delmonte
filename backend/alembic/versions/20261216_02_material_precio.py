"""Precio en USD por barra o unidad del material (reemplaza la decisión D7)."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261216_02"
down_revision: str | Sequence[str] | None = "20261216_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("material", sa.Column("precio", sa.Numeric(14, 2), nullable=True))
    op.create_check_constraint(op.f("ck_material_precio"), "material", "precio >= 0")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_material_precio"), "material", type_="check")
    op.drop_column("material", "precio")
