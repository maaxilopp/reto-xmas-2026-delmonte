"""regla de pulido: se cuenta por puntos de unión (#10)

Se pule lo mismo que se suelda, así que cuenta lo mismo que la soldadura. Sin esta regla el pulido
daba cero horas. Los minutos son de ejemplo, no mediciones del cliente: quedan "a validar".

Revision ID: a5d20c7e8f14
Revises: d7a1f0c3b952
Create Date: 2026-12-11 14:00:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "a5d20c7e8f14"
down_revision: str | Sequence[str] | None = "d7a1f0c3b952"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Si alguien ya cargó una regla de pulido no se agrega otra: empatarían y no se usaría ninguna.
    op.execute(
        "INSERT INTO regla_tiempo (tarea_id, se_cuenta_por, preparacion_min, min_oficial,"
        " min_medio_oficial, min_peon, activa, estado_medicion)"
        " SELECT t.id, 'uniones', 5, 0, 3, 0, true, 'a validar' FROM tarea t"
        " WHERE t.nombre = 'pulido'"
        " AND NOT EXISTS (SELECT 1 FROM regla_tiempo r WHERE r.tarea_id = t.id)"
    )


def downgrade() -> None:
    # Solo la de ejemplo: si ya le cambiaron los tiempos, se conserva.
    op.execute(
        "DELETE FROM regla_tiempo r USING tarea t WHERE r.tarea_id = t.id AND t.nombre = 'pulido'"
        " AND r.se_cuenta_por = 'uniones' AND r.condicion IS NULL AND r.preparacion_min = 5"
        " AND r.min_oficial = 0 AND r.min_medio_oficial = 3 AND r.min_peon = 0"
        " AND r.estado_medicion = 'a validar'"
    )
