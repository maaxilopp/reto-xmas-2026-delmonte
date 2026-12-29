"""detalle_estimacion.regla_id: la regla de tiempo que se aplicó (#17)

Nullable: los detalles viejos no la tienen y la ficha no inventa reglas para ellos.

Revision ID: f1a8b3c5d702
Revises: d5a2c7e18f93
Create Date: 2026-12-12 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f1a8b3c5d702"
down_revision: str | Sequence[str] | None = "d5a2c7e18f93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("detalle_estimacion", sa.Column("regla_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_detalle_estimacion_regla_id_regla_tiempo"),
        "detalle_estimacion",
        "regla_tiempo",
        ["regla_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_detalle_estimacion_regla_id_regla_tiempo"),
        "detalle_estimacion",
        type_="foreignkey",
    )
    op.drop_column("detalle_estimacion", "regla_id")
