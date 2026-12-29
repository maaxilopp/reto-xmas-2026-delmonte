"""perfiles del Excel del cliente con kg/m y largo de barra (#11)

Revision ID: f2b6c1d9a047
Revises: 20261211_01
Create Date: 2026-12-13

Suma al catálogo los perfiles de las hojas del Excel del cliente (julio 2026) que faltaban:
cuadrados, planchuelas, PNC y tubulares. Las chapas, insumos y herrajes genéricos y el largo de
barra de los perfiles existentes los carga f1c8a27d5b36. Solo datos técnicos, sin precios (D7).

- Largo de barra: 6 m, como en f1c8a27d5b36. La planchuela 5" x 1/4" va de 3 m (así en el Excel).
- kg/m: el del Excel si está a ±6 % del teórico (acero 7,85 g/cm³). Si falta o no cierra, el
  teórico: cuadrados (el Excel trae pesos de redondo), tubulares (traen kg/m² de la chapa) y las
  planchuelas 1 1/8" x 1/8" y 1 1/2" x 5/16".
- La barra antipánico y los brazos cierra puertas de la semilla pasan a subfamilia "maniobra".

Se saltean 26 perfiles del Excel que f1c8a27d5b36 ya carga con otro nombre (mismo perfil,
medidas y espesor: caños cuadrados, rectangulares y redondos de 1,6 y 2 mm, y macizos 10, 12 y 16).

Quedan afuera, a propósito: las filas marcadas "--", PNC chicos sin peso, PNC 160 (pesa menos
que el 140) y los caños negros de proveedor sin medidas claras.
"""

from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa

from alembic import op

revision: str = "f2b6c1d9a047"
down_revision: str | Sequence[str] | None = "20261211_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LARGO_BARRA = "6"

# Herrajes de c4ad99046e7b que quedaron sin subfamilia.
HERRAJES_DE_MANIOBRA = (
    "Barra antipanico Jake",
    "Brazo cierra puertas 40/65kg",
    "Brazo cierra puertas 60/80kg",
    "Brazo cierra puertas 80/100kg",
)

# nombre, familia, subfamilia, unidad, peso_kg_m, largo_barra_m, hueco
MATERIALES = (
    # Cuadrados macizos: lado² · 7,85 / 1000
    ("Cuadrado 14 mm", "perfil", None, "barra", "1.54", LARGO_BARRA, False),
    ("Cuadrado 19 mm", "perfil", None, "barra", "2.83", LARGO_BARRA, False),
    # Planchuelas
    ('Planchuela 5/8" x 1/8"', "perfil", None, "barra", "0.4", LARGO_BARRA, False),
    ('Planchuela 7/8" x 1/8"', "perfil", None, "barra", "0.56", LARGO_BARRA, False),
    ('Planchuela 1" x 1/8"', "perfil", None, "barra", "0.64", LARGO_BARRA, False),
    ('Planchuela 1 1/8" x 1/8"', "perfil", None, "barra", "0.71", LARGO_BARRA, False),
    ('Planchuela 1 1/4" x 1/8"', "perfil", None, "barra", "0.82", LARGO_BARRA, False),
    ('Planchuela 1 1/2" x 1/8"', "perfil", None, "barra", "0.98", LARGO_BARRA, False),
    ('Planchuela 2" x 1/8"', "perfil", None, "barra", "1.3", LARGO_BARRA, False),
    ('Planchuela 5/8" x 3/16"', "perfil", None, "barra", "0.6", LARGO_BARRA, False),
    ('Planchuela 7/8" x 3/16"', "perfil", None, "barra", "0.84", LARGO_BARRA, False),
    ('Planchuela 1" x 3/16"', "perfil", None, "barra", "0.96", LARGO_BARRA, False),
    ('Planchuela 1 1/4" x 3/16"', "perfil", None, "barra", "1.23", LARGO_BARRA, False),
    ('Planchuela 1 1/2" x 3/16"', "perfil", None, "barra", "1.47", LARGO_BARRA, False),
    ('Planchuela 1 3/4" x 3/16"', "perfil", None, "barra", "1.75", LARGO_BARRA, False),
    ('Planchuela 2" x 3/16"', "perfil", None, "barra", "1.95", LARGO_BARRA, False),
    ('Planchuela 5/8" x 1/4"', "perfil", None, "barra", "0.8", LARGO_BARRA, False),
    ('Planchuela 1" x 1/4"', "perfil", None, "barra", "1.28", LARGO_BARRA, False),
    ('Planchuela 1 1/4" x 1/4"', "perfil", None, "barra", "1.64", LARGO_BARRA, False),
    ('Planchuela 1 1/2" x 1/4"', "perfil", None, "barra", "1.95", LARGO_BARRA, False),
    ('Planchuela 2" x 1/4"', "perfil", None, "barra", "2.6", LARGO_BARRA, False),
    ('Planchuela 2 1/2" x 1/4"', "perfil", None, "barra", "3.25", LARGO_BARRA, False),
    ('Planchuela 3" x 1/4"', "perfil", None, "barra", "3.9", LARGO_BARRA, False),
    ('Planchuela 4" x 1/4"', "perfil", None, "barra", "5.13", LARGO_BARRA, False),
    ('Planchuela 5" x 1/4"', "perfil", None, "barra", "6.45", "3", False),
    ('Planchuela 3/4" x 5/16"', "perfil", None, "barra", "1.2", LARGO_BARRA, False),
    ('Planchuela 1" x 5/16"', "perfil", None, "barra", "1.6", LARGO_BARRA, False),
    ('Planchuela 1 1/2" x 5/16"', "perfil", None, "barra", "2.37", LARGO_BARRA, False),
    ('Planchuela 2" x 5/16"', "perfil", None, "barra", "3.25", LARGO_BARRA, False),
    ('Planchuela 2" x 3/8"', "perfil", None, "barra", "3.9", LARGO_BARRA, False),
    # PNC
    ("Perfil PNC 80x12", "perfil", None, "barra", "8.64", LARGO_BARRA, False),
    ("Perfil PNC 100x12", "perfil", None, "barra", "10.6", LARGO_BARRA, False),
    ("Perfil PNC 120x12", "perfil", None, "barra", "13.35", LARGO_BARRA, False),
    ("Perfil PNC 140x12", "perfil", None, "barra", "16.01", LARGO_BARRA, False),
    ("Perfil PNC 180x12", "perfil", None, "barra", "21.98", LARGO_BARRA, False),
    ("Perfil PNC 200x12", "perfil", None, "barra", "25.28", LARGO_BARRA, False),
    # Tubulares rectangulares: (2·(a + b) − 4·e) · e · 7,85 / 1000
    ("Tubular 15x15 x 1.2 mm", "perfil", None, "barra", "0.52", LARGO_BARRA, True),
    ("Tubular 15x15 x 1.6 mm", "perfil", None, "barra", "0.67", LARGO_BARRA, True),
    ("Tubular 70x70 x 1.6 mm", "perfil", None, "barra", "3.44", LARGO_BARRA, True),
    ("Tubular 70x70 x 2.0 mm", "perfil", None, "barra", "4.27", LARGO_BARRA, True),
    ("Tubular 80x80 x 1.6 mm", "perfil", None, "barra", "3.94", LARGO_BARRA, True),
    ("Tubular 80x80 x 2.0 mm", "perfil", None, "barra", "4.9", LARGO_BARRA, True),
    ("Tubular 80x80 x 3.0 mm", "perfil", None, "barra", "7.25", LARGO_BARRA, True),
    ("Tubular 100x100 x 1.6 mm", "perfil", None, "barra", "4.94", LARGO_BARRA, True),
    ("Tubular 100x100 x 3.2 mm", "perfil", None, "barra", "9.73", LARGO_BARRA, True),
    ("Tubular 100x100 x 4.0 mm", "perfil", None, "barra", "12.06", LARGO_BARRA, True),
    ("Tubular 100x100 x 4.75 mm", "perfil", None, "barra", "14.21", LARGO_BARRA, True),
    ("Tubular 15x25 x 1.6 mm", "perfil", None, "barra", "0.92", LARGO_BARRA, True),
    ("Tubular 20x30 x 1.6 mm", "perfil", None, "barra", "1.18", LARGO_BARRA, True),
    ("Tubular 20x50 x 1.6 mm", "perfil", None, "barra", "1.68", LARGO_BARRA, True),
    ("Tubular 25x50 x 1.6 mm", "perfil", None, "barra", "1.8", LARGO_BARRA, True),
    ("Tubular 30x40 x 1.6 mm", "perfil", None, "barra", "1.68", LARGO_BARRA, True),
    ("Tubular 30x40 x 2.0 mm", "perfil", None, "barra", "2.07", LARGO_BARRA, True),
    ("Tubular 30x60 x 2.0 mm", "perfil", None, "barra", "2.7", LARGO_BARRA, True),
    ("Tubular 30x70 x 1.6 mm", "perfil", None, "barra", "2.43", LARGO_BARRA, True),
    ("Tubular 30x70 x 2.0 mm", "perfil", None, "barra", "3.01", LARGO_BARRA, True),
    ("Tubular 40x100 x 1.6 mm", "perfil", None, "barra", "3.44", LARGO_BARRA, True),
    ("Tubular 40x100 x 2.0 mm", "perfil", None, "barra", "4.27", LARGO_BARRA, True),
    # Tubulares redondos: π · (D − e) · e · 7,85 / 1000, con D en pulgadas × 25,4
    ('Tubular redondo Ø5/8" x 1.2 mm', "perfil", None, "barra", "0.43", LARGO_BARRA, True),
    ('Tubular redondo Ø3/4" x 1.2 mm', "perfil", None, "barra", "0.53", LARGO_BARRA, True),
    ('Tubular redondo Ø7/8" x 1.2 mm', "perfil", None, "barra", "0.62", LARGO_BARRA, True),
    ('Tubular redondo Ø1" x 1.2 mm', "perfil", None, "barra", "0.72", LARGO_BARRA, True),
    ('Tubular redondo Ø1 1/4" x 1.2 mm', "perfil", None, "barra", "0.9", LARGO_BARRA, True),
    ('Tubular redondo Ø1 3/4" x 1.6 mm', "perfil", None, "barra", "1.69", LARGO_BARRA, True),
    ('Tubular redondo Ø2 1/4" x 1.6 mm', "perfil", None, "barra", "2.19", LARGO_BARRA, True),
    ('Tubular redondo Ø2 1/2" x 1.6 mm', "perfil", None, "barra", "2.44", LARGO_BARRA, True),
    ('Tubular redondo Ø2 1/2" x 2.0 mm', "perfil", None, "barra", "3.03", LARGO_BARRA, True),
    ('Tubular redondo Ø3" x 1.6 mm', "perfil", None, "barra", "2.94", LARGO_BARRA, True),
    ('Tubular redondo Ø3" x 2.0 mm', "perfil", None, "barra", "3.66", LARGO_BARRA, True),
    ('Tubular redondo Ø3 1/2" x 1.6 mm', "perfil", None, "barra", "3.44", LARGO_BARRA, True),
    ('Tubular redondo Ø4" x 2.0 mm', "perfil", None, "barra", "4.91", LARGO_BARRA, True),
    ('Tubular redondo Ø5" x 2.0 mm', "perfil", None, "barra", "6.17", LARGO_BARRA, True),
)

material = sa.table(
    "material",
    sa.column("nombre", sa.String),
    sa.column("familia", sa.String),
    sa.column("subfamilia", sa.String),
    sa.column("unidad", sa.String),
    sa.column("peso_kg_m", sa.Numeric),
    sa.column("largo_barra_m", sa.Numeric),
    sa.column("hueco", sa.Boolean),
    sa.column("activo", sa.Boolean),
)


def upgrade() -> None:
    """Upgrade schema. Si ya hay un material con ese nombre, no lo repite."""
    op.execute(
        sa.text(
            "UPDATE material SET subfamilia = 'maniobra' WHERE nombre IN :nombres"
            " AND subfamilia IS NULL"
        ).bindparams(sa.bindparam("nombres", list(HERRAJES_DE_MANIOBRA), expanding=True))
    )
    conexion = op.get_bind()
    existentes = set(conexion.scalars(sa.select(material.c.nombre)))
    nuevos = [
        {
            "nombre": nombre,
            "familia": familia,
            "subfamilia": subfamilia,
            "unidad": unidad,
            "peso_kg_m": Decimal(peso),
            "largo_barra_m": Decimal(largo),
            "hueco": hueco,
            "activo": True,
        }
        for nombre, familia, subfamilia, unidad, peso, largo, hueco in MATERIALES
        if nombre not in existentes
    ]
    if nuevos:
        op.bulk_insert(material, nuevos)


def downgrade() -> None:
    """Downgrade schema. No borra los materiales que ya usa algún ítem."""
    op.execute(
        sa.text(
            "DELETE FROM material WHERE nombre IN :nombres"
            " AND NOT EXISTS (SELECT 1 FROM lleva WHERE lleva.material_id = material.id)"
        ).bindparams(sa.bindparam("nombres", [m[0] for m in MATERIALES], expanding=True))
    )
    op.execute(
        sa.text(
            "UPDATE material SET subfamilia = NULL WHERE nombre IN :nombres"
            " AND subfamilia = 'maniobra'"
        ).bindparams(sa.bindparam("nombres", list(HERRAJES_DE_MANIOBRA), expanding=True))
    )
