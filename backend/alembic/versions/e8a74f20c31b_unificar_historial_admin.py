"""Unir el historial previo de HU16 con la rama de administracion.

Revision ID: e8a74f20c31b
Revises: c7e2a4b91d63, dc43ee1daf10
"""

from collections.abc import Sequence

revision: str = "e8a74f20c31b"
down_revision: str | Sequence[str] | None = ("c7e2a4b91d63", "dc43ee1daf10")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Une ambos historiales ya aplicados."""


def downgrade() -> None:
    """No hay cambios de esquema que revertir."""
