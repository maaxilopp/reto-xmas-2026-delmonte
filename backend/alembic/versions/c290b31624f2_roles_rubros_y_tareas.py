"""Carga los roles y las tareas iniciales (HU02). No crea tablas: ya están en el modelo base.

Revision ID: c290b31624f2
Revises: 20261208_01
Create Date: 2026-12-08 19:11:56.208113

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c290b31624f2"
down_revision: str | Sequence[str] | None = "20261208_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("oficial", "medio oficial", "peon")

# Armar/soldar es "soldadura" y colocación de herrajes es "herrajes": ya las creó la migración
# de reglas de tiempo y no se tocan. Plegado, curvado y cilindrado se mandan a hacer afuera.
TAREAS = [
    ("perforado", "taller"),
    ("enderezado", "taller"),
    ("pulido", "taller"),
    ("colocacion", "colocacion"),
]

# Tablas que apuntan a rol y tarea: no se borra lo que ya usaron.
USO_ROL = ("detalle_estimacion", "registro_horas")
USO_TAREA = ("regla_tiempo", "detalle_estimacion", "registro_horas")


def upgrade() -> None:
    for nombre in ROLES:
        op.execute(
            sa.text(
                "INSERT INTO rol (nombre, activo) SELECT :n, true "
                "WHERE NOT EXISTS (SELECT 1 FROM rol WHERE nombre = :n)"
            ).bindparams(n=nombre)
        )
    for nombre, rubro in TAREAS:
        op.execute(
            sa.text(
                "INSERT INTO tarea (nombre, rubro, activa) SELECT :n, :r, true "
                "WHERE NOT EXISTS (SELECT 1 FROM tarea WHERE nombre = :n)"
            ).bindparams(n=nombre, r=rubro)
        )


def _borrar_sin_uso(tabla: str, fk: str, nombres, usos) -> None:
    sin_uso = " AND ".join(
        f"NOT EXISTS (SELECT 1 FROM {u} WHERE {u}.{fk} = {tabla}.id)" for u in usos
    )
    op.execute(
        sa.text(f"DELETE FROM {tabla} WHERE nombre IN :nombres AND {sin_uso}").bindparams(
            sa.bindparam("nombres", expanding=True, value=list(nombres))
        )
    )


def downgrade() -> None:
    _borrar_sin_uso("rol", "rol_id", ROLES, USO_ROL)
    _borrar_sin_uso("tarea", "tarea_id", [n for n, _ in TAREAS], USO_TAREA)
