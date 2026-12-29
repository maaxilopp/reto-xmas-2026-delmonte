"""seed catalogo de materiales (parcial)

Revision ID: c4ad99046e7b
Revises: 7a1c3e9d2f40
Create Date: 2026-12-10

Catálogo inicial (#11) sacado de las hojas de materiales del Excel del cliente (julio 2026).
Solo datos técnicos: sin precios, proveedores ni fechas (decisión D7).

Carga lo que está validado: Redondos, T, Ángulos, PNI y cerraduras. Quedan afuera, a propósito:
Cuadrados (los pesos del Excel son los de un redondo), tubulares, chapas y el resto de las hojas
(ver el ticket de seguimiento). El largo de barra queda vacío: el Excel no lo trae.
Los pesos van con los decimales del Excel; la columna es NUMERIC(10,2) y la base los redondea.
"""

from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa

from alembic import op

revision: str = "c4ad99046e7b"
down_revision: str | Sequence[str] | None = "7a1c3e9d2f40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# nombre, familia, subfamilia, unidad, peso_kg_m, hueco
MATERIALES = (
    ("Redondo Ø6 mm", "perfil", None, "barra", "0.2279", False),
    ("Redondo Ø8 mm", "perfil", None, "barra", "0.39", False),
    ("Redondo Ø10 mm", "perfil", None, "barra", "0.6194", False),
    ("Redondo Ø12 mm", "perfil", None, "barra", "0.894", False),
    ("Redondo Ø14 mm", "perfil", None, "barra", "1.2248", False),
    ("Redondo Ø16 mm", "perfil", None, "barra", "1.55", False),
    ("Redondo Ø19 mm", "perfil", None, "barra", "2.229", False),
    ("Redondo Ø22 mm", "perfil", None, "barra", "2.984", False),
    ("Redondo Ø25 mm", "perfil", None, "barra", "3.8617", False),
    ('Perfil T 5/8" x 1/8"', "perfil", None, "barra", "0.71", False),
    ('Perfil T 3/4" x 1/8"', "perfil", None, "barra", "0.9", False),
    ('Perfil T 7/8" x 1/8"', "perfil", None, "barra", "1.15", False),
    ('Perfil T 1 1/8" x 1/8"', "perfil", None, "barra", "1.35", False),
    ('Perfil T 1 1/4" x 1/8"', "perfil", None, "barra", "1.5", False),
    ('Perfil T 1 1/2" x 1/8"', "perfil", None, "barra", "1.85", False),
    ('Perfil T 1" x 3/16"', "perfil", None, "barra", "1.78", False),
    ('Perfil T 1 1/4" x 3/16"', "perfil", None, "barra", "2.23", False),
    ('Perfil T 1 3/4" x 3/16"', "perfil", None, "barra", "3.18", False),
    ('Perfil T 2" x 3/16"', "perfil", None, "barra", "3.72", False),
    ('Perfil T 2" x 1/4"', "perfil", None, "barra", "4.85", False),
    ('Perfil T 2 1/4" x 1/4"', "perfil", None, "barra", "5.5", False),
    ('Perfil T 2 1/2" x 1/4"', "perfil", None, "barra", "6.1", False),
    ('Perfil T 2 1/4" x 5/16"', "perfil", None, "barra", "6.75", False),
    ('Perfil T 2 1/2" x 5/16"', "perfil", None, "barra", "7.5", False),
    ('Ángulo 1/2" x 1/8"', "perfil", None, "barra", "0.55", False),
    ('Ángulo 5/8" x 1/8"', "perfil", None, "barra", "0.71", False),
    ('Ángulo 3/4" x 1/8"', "perfil", None, "barra", "0.89", False),
    ('Ángulo 7/8" x 1/8"', "perfil", None, "barra", "1.03", False),
    ('Ángulo 1" x 1/8"', "perfil", None, "barra", "1.19", False),
    ('Ángulo 1 1/8" x 1/8"', "perfil", None, "barra", "1.35", False),
    ('Ángulo 1 1/4" x 1/8"', "perfil", None, "barra", "1.51", False),
    ('Ángulo 1 3/8" x 1/8"', "perfil", None, "barra", "1.62", False),
    ('Ángulo 1 1/2" x 1/8"', "perfil", None, "barra", "1.82", False),
    ('Ángulo 2" x 1/8"', "perfil", None, "barra", "2.5", False),
    ('Ángulo 1" x 3/16"', "perfil", None, "barra", "1.78", False),
    ('Ángulo 1 1/8" x 3/16"', "perfil", None, "barra", "1.94", False),
    ('Ángulo 1 1/4" x 3/16"', "perfil", None, "barra", "2.17", False),
    ('Ángulo 1 3/8" x 3/16"', "perfil", None, "barra", "2.5", False),
    ('Ángulo 1 1/2" x 3/16"', "perfil", None, "barra", "2.65", False),
    ('Ángulo 1 3/4" x 3/16"', "perfil", None, "barra", "3.12", False),
    ('Ángulo 2" x 3/16"', "perfil", None, "barra", "3.7", False),
    ('Ángulo 2 1/4" x 3/16"', "perfil", None, "barra", "4.09", False),
    ('Ángulo 2 1/2" x 3/16"', "perfil", None, "barra", "4.57", False),
    ('Ángulo 1" x 1/4"', "perfil", None, "barra", "2.22", False),
    ('Ángulo 1 1/8" x 1/4"', "perfil", None, "barra", "2.53", False),
    ('Ángulo 1 1/4" x 1/4"', "perfil", None, "barra", "2.9", False),
    ('Ángulo 1 3/8" x 1/4"', "perfil", None, "barra", "3.15", False),
    ('Ángulo 1 1/2" x 1/4"', "perfil", None, "barra", "3.44", False),
    ('Ángulo 1 3/4" x 1/4"', "perfil", None, "barra", "4.25", False),
    ('Ángulo 2" x 1/4"', "perfil", None, "barra", "4.76", False),
    ('Ángulo 2 1/4" x 1/4"', "perfil", None, "barra", "5.5", False),
    ('Ángulo 2 1/2" x 1/4"', "perfil", None, "barra", "6.31", False),
    ('Ángulo 2 3/4" x 1/4"', "perfil", None, "barra", "6.8", False),
    ('Ángulo 3" x 1/4"', "perfil", None, "barra", "7.29", False),
    ('Ángulo 2 1/4" x 5/16"', "perfil", None, "barra", "6.96", False),
    ('Ángulo 2 1/2" x 5/16"', "perfil", None, "barra", "7.86", False),
    ('Ángulo 2 3/4" x 5/16"', "perfil", None, "barra", "8.4", False),
    ('Ángulo 3 1/2" x 5/16"', "perfil", None, "barra", "11.1", False),
    ('Ángulo 2" x 3/8"', "perfil", None, "barra", "6.99", False),
    ('Ángulo 2 1/4" x 3/8"', "perfil", None, "barra", "8.03", False),
    ('Ángulo 2 1/2" x 3/8"', "perfil", None, "barra", "8.78", False),
    ('Ángulo 2 3/4" x 3/8"', "perfil", None, "barra", "9.82", False),
    ('Ángulo 3 1/2" x 3/8"', "perfil", None, "barra", "13", False),
    ('Ángulo 4" x 3/8"', "perfil", None, "barra", "14.58", False),
    ("Perfil PNI 80x12", "perfil", None, "barra", "6", False),
    ("Perfil PNI 100x12", "perfil", None, "barra", "8.3", False),
    ("Perfil PNI 120x12", "perfil", None, "barra", "11.2", False),
    ("Perfil PNI 140x12", "perfil", None, "barra", "14.3", False),
    ("Perfil PNI 160x12", "perfil", None, "barra", "17.9", False),
    ("Perfil PNI 180x12", "perfil", None, "barra", "21.9", False),
    ("Perfil PNI 200x12", "perfil", None, "barra", "26.23", False),
    ("Perfil PNI 240x12", "perfil", None, "barra", "36.2", False),
    ("Perfil PNI 260x12", "perfil", None, "barra", "41.9", False),
    ("Cerrojo Star 200s", "herraje", "cierre", "unidad", None, None),
    ("Cerradura Star 210s", "herraje", "cierre", "unidad", None, None),
    ("Cerrojo Star 501", "herraje", "cierre", "unidad", None, None),
    ("Cerradura Star 101", "herraje", "cierre", "unidad", None, None),
    ("Cerrojo Star 225", "herraje", "cierre", "unidad", None, None),
    ("Cerradura Star 525", "herraje", "cierre", "unidad", None, None),
    ("Cerradura Star 720", "herraje", "cierre", "unidad", None, None),
    ("Cerradura multipunto Star 2100", "herraje", "cierre", "unidad", None, None),
    ("Cerradura Consorcio", "herraje", "cierre", "unidad", None, None),
    ("Cerrojo eléctrico", "herraje", "cierre", "unidad", None, None),
    ("Pestillo", "herraje", "cierre", "unidad", None, None),
    ("Aldabilla", "herraje", "cierre", "unidad", None, None),
    ("Cierre estrella", "herraje", "cierre", "unidad", None, None),
    ("Barra antipanico Jake", "herraje", None, "unidad", None, None),
    ("Brazo cierra puertas 40/65kg", "herraje", None, "unidad", None, None),
    ("Brazo cierra puertas 60/80kg", "herraje", None, "unidad", None, None),
    ("Brazo cierra puertas 80/100kg", "herraje", None, "unidad", None, None),
)

material = sa.table(
    "material",
    sa.column("nombre", sa.String),
    sa.column("familia", sa.String),
    sa.column("subfamilia", sa.String),
    sa.column("unidad", sa.String),
    sa.column("peso_kg_m", sa.Numeric),
    sa.column("hueco", sa.Boolean),
    sa.column("activo", sa.Boolean),
)


def upgrade() -> None:
    """Upgrade schema. Si ya hay un material con ese nombre, no lo repite."""
    conexion = op.get_bind()
    existentes = set(conexion.scalars(sa.select(material.c.nombre)))
    nuevos = [
        {
            "nombre": nombre,
            "familia": familia,
            "subfamilia": subfamilia,
            "unidad": unidad,
            "peso_kg_m": None if peso is None else Decimal(peso),
            "hueco": hueco,
            "activo": True,
        }
        for nombre, familia, subfamilia, unidad, peso, hueco in MATERIALES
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
