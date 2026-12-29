"""login con cédula: `usuario.cedula` reemplaza a `usuario.email` (HU01)

Revision ID: d7a1f0c3b952
Revises: e4f34b96278f
Create Date: 2026-12-11 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d7a1f0c3b952"
down_revision: str | Sequence[str] | None = "e4f34b96278f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("cedula", sa.String(length=8), nullable=True))
    # El usuario de los datos de ejemplo es el único al que se le puede asignar una cédula.
    op.execute("UPDATE usuario SET cedula = '12345672' WHERE email = 'demo@example.test'")
    sin_cedula = op.get_bind().scalar(sa.text("SELECT count(*) FROM usuario WHERE cedula IS NULL"))
    if sin_cedula:
        raise RuntimeError(
            f"Hay {sin_cedula} usuario(s) sin cédula. Si es una base de prueba, borrala con "
            "`docker compose down -v`; si no, hay que cargarles la cédula antes de migrar."
        )
    op.alter_column("usuario", "cedula", nullable=False)
    op.create_unique_constraint(op.f("uq_usuario_cedula"), "usuario", ["cedula"])
    op.create_check_constraint(
        op.f("ck_usuario_cedula_formato"), "usuario", "cedula ~ '^[1-9][0-9]{6,7}$'"
    )
    op.drop_constraint(op.f("uq_usuario_email"), "usuario", type_="unique")
    op.drop_column("usuario", "email")


def downgrade() -> None:
    op.add_column("usuario", sa.Column("email", sa.String(length=120), nullable=True))
    # El mail original no se puede recuperar: queda uno de relleno, único por usuario.
    op.execute(
        "UPDATE usuario SET email = CASE WHEN cedula = '12345672' THEN 'demo@example.test'"
        " ELSE 'usuario-' || id || '@example.test' END"
    )
    op.alter_column("usuario", "email", nullable=False)
    op.create_unique_constraint(op.f("uq_usuario_email"), "usuario", ["email"])
    op.drop_constraint(op.f("ck_usuario_cedula_formato"), "usuario", type_="check")
    op.drop_constraint(op.f("uq_usuario_cedula"), "usuario", type_="unique")
    op.drop_column("usuario", "cedula")
