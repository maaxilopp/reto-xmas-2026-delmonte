"""unificar heads antes de hu16

Revision ID: dc43ee1daf10
Revises: 20261208_01, bed1ec1b128b
"""

from collections.abc import Sequence

revision: str = "dc43ee1daf10"
down_revision: str | Sequence[str] | None = ("20261208_01", "bed1ec1b128b")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Une las ramas historicas sin cambios de esquema."""


def downgrade() -> None:
    """No hay cambios de esquema que revertir."""
