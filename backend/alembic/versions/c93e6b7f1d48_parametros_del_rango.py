"""factores para el rango de horas de soldadura (Core #11)

Multiplican los minutos por unidad de soldadura; la preparación no varía. Salen del % del tiempo que
el soldador está soldando (TWI, Job Knowledge 96): el punto medio dividido por cada extremo.
Electrodo 15-30 %, MIG 30-45 %, TIG 25-40 %. Las demás tareas no tienen factor: mínimo = máximo.
Son datos de industria, no mediciones de Delmonte.

Revision ID: c93e6b7f1d48
Revises: b81f4d2a6c37
Create Date: 2026-12-11 17:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c93e6b7f1d48"
down_revision: str | Sequence[str] | None = "b81f4d2a6c37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARAMETROS = [
    ("rango_min_electrodo", "0.75", "Soldadura con electrodo: minutos por unidad del mínimo"),
    ("rango_max_electrodo", "1.5", "Soldadura con electrodo: minutos por unidad del máximo"),
    ("rango_min_mig", "0.83", "Soldadura MIG: minutos por unidad del mínimo"),
    ("rango_max_mig", "1.25", "Soldadura MIG: minutos por unidad del máximo"),
    ("rango_min_tig", "0.81", "Soldadura TIG: minutos por unidad del mínimo"),
    ("rango_max_tig", "1.3", "Soldadura TIG: minutos por unidad del máximo"),
]


def upgrade() -> None:
    for clave, valor, descripcion in PARAMETROS:
        op.execute(
            sa.text(
                "INSERT INTO parametro (clave, valor, descripcion) VALUES (:c, :v, :d)"
                " ON CONFLICT (clave) DO NOTHING"
            ).bindparams(c=clave, v=valor, d=descripcion)
        )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM parametro WHERE clave IN :claves").bindparams(
            sa.bindparam("claves", expanding=True, value=[c for c, _, _ in PARAMETROS])
        )
    )
