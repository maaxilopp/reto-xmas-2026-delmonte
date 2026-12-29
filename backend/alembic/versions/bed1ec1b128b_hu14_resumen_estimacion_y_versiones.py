"""hu14 resumen estimacion y versiones

Revision ID: bed1ec1b128b
Revises: b3b3d8710a92
"""

from collections.abc import Sequence

revision: str = "bed1ec1b128b"
down_revision: str | Sequence[str] | None = "b3b3d8710a92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No agrega cambios de esquema; conserva el historial de HU14."""


def downgrade() -> None:
    """No hay cambios de esquema que revertir."""
