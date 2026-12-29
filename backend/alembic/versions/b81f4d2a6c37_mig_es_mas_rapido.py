"""soldar con MIG lleva menos tiempo que con electrodo, no un 30 % más (#10)

El 30 % que dijo el cliente es del presupuesto, no del tiempo. Los minutos siguen "a validar", pero ahora
salen de una cuenta: minutos por metro = 100 / velocidad (cm/min) / % de arco.
- Velocidad en chapa fina (guías de Lincoln Electric): E6013, 41 cm/min; MIG corto circuito, 45.
- % de arco (TWI, Job Knowledge 96), punto medio: electrodo 15-30 %, MIG 30-45 %.
Da 11 min/m con electrodo y 6 con MIG. Por unión (caño de 40x40, 16 cm de cordón) MIG ahorra unos
0,8 min de los 5 de electrodo, que también incluyen armar.

Revision ID: b81f4d2a6c37
Revises: a5d20c7e8f14
Create Date: 2026-12-11 16:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b81f4d2a6c37"
down_revision: str | Sequence[str] | None = "a5d20c7e8f14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# se_cuenta_por, condicion, minutos de oficial antes, después
CAMBIOS = [
    ("uniones", "proceso_soldadura=mig", "6.5", "4.2"),
    ("metros_soldadura", "proceso_soldadura=mig", "15.6", "6"),
    ("metros_soldadura", "proceso_soldadura=electrodo|tig", "12", "11"),
]


def _cambiar(campo: str, condicion: str, de: str, a: str) -> None:
    # Solo si la regla conserva el valor de ejemplo: lo que ya ajustaron no se toca.
    op.execute(
        sa.text(
            "UPDATE regla_tiempo r SET min_oficial = CAST(:a AS numeric) FROM tarea t"
            " WHERE r.tarea_id = t.id AND t.nombre = 'soldadura' AND r.se_cuenta_por = :campo"
            " AND r.condicion = :condicion AND r.min_oficial = CAST(:de AS numeric)"
            " AND r.estado_medicion = 'a validar'"
        ).bindparams(campo=campo, condicion=condicion, de=de, a=a)
    )


def upgrade() -> None:
    for campo, condicion, antes, despues in CAMBIOS:
        _cambiar(campo, condicion, antes, despues)


def downgrade() -> None:
    for campo, condicion, antes, despues in CAMBIOS:
        _cambiar(campo, condicion, despues, antes)
