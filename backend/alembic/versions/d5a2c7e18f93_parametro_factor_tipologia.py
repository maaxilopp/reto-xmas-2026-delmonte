"""factor de tipología compleja (Core #24)

Multiplica el factor de complejidad de las tareas de fabricación (rubro taller) de los ítems
de tipología compleja (hoja celosía o francesa, alero curvo). Valor inicial sujeto a
validación con el cliente.

Revision ID: d5a2c7e18f93
Revises: c93e6b7f1d48
Create Date: 2026-12-11 19:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d5a2c7e18f93"
down_revision: str | Sequence[str] | None = "c93e6b7f1d48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CLAVE = "factor_tipologia_compleja"


def upgrade() -> None:
    op.execute(
        sa.text(
            "INSERT INTO parametro (clave, valor, descripcion) VALUES (:c, :v, :d)"
            " ON CONFLICT (clave) DO NOTHING"
        ).bindparams(
            c=CLAVE,
            v="1.1",
            d="Multiplicador de fabricación para tipologías complejas (valor sujeto a validación con el cliente)",
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM parametro WHERE clave = :c").bindparams(c=CLAVE))
