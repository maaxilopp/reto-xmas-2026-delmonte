"""Permite procesamientos de transcripción sin adjuntar un archivo de audio."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261214_01"
down_revision: str | Sequence[str] | None = "e8a74f20c31b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("procesamiento", sa.Column("calculo_id", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE procesamiento AS p
        SET calculo_id = a.calculo_id
        FROM archivo AS a
        WHERE p.archivo_id = a.id AND p.calculo_id IS NULL
        """
    )
    op.alter_column("procesamiento", "archivo_id", existing_type=sa.Integer(), nullable=True)
    op.create_foreign_key(
        op.f("fk_procesamiento_calculo_id_calculo"),
        "procesamiento",
        "calculo",
        ["calculo_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_procesamiento_calculo_id"), "procesamiento", ["calculo_id"], unique=False
    )


def downgrade() -> None:
    # La versión anterior no puede representar procesamientos sin archivo adjunto.
    op.execute("DELETE FROM procesamiento WHERE archivo_id IS NULL")
    op.drop_index(op.f("ix_procesamiento_calculo_id"), table_name="procesamiento")
    op.drop_constraint(
        op.f("fk_procesamiento_calculo_id_calculo"), "procesamiento", type_="foreignkey"
    )
    op.drop_column("procesamiento", "calculo_id")
    op.alter_column("procesamiento", "archivo_id", existing_type=sa.Integer(), nullable=False)
