"""catalogo generico de herreria (chapas, insumos y herrajes)

Revision ID: f1c8a27d5b36
Revises: a9c4e7d2b613
Create Date: 2026-12-12

Completa el catálogo semilla (#11) con materiales típicos de una herrería uruguaya: caños y
hierro macizo (perfiles huecos y macizos, 6 m, peso teórico del acero), chapas, insumos y herrajes de movimiento, cierre y maniobra. Solo datos técnicos, sin precios (D7).
Genéricos: el cliente los revisa y corrige desde el ABM de materiales.

También pone largo de barra de 6 m a los perfiles que no lo tenían (el Excel no lo traía).
Si ya hay un material con ese nombre, no lo repite. El downgrade borra solo estos materiales
(por nombre, y no los que ya usa algún ítem); el largo de barra completado se deja como está.
"""

import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

import sqlalchemy as sa

from alembic import op

revision: str = "f1c8a27d5b36"
down_revision: str | Sequence[str] | None = "a9c4e7d2b613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# nombre, familia, subfamilia, unidad
MATERIALES = (
    # Chapas: lisa, plegada y perforada, en espesores comunes (mm). Se miden en m².
    *(
        (f"Chapa lisa {e} mm", "chapa", None, "m²")
        for e in ("0,9", "1,25", "1,6", "2", "2,5", "3,2", "4,75", "6,35")
    ),
    *((f"Chapa plegada {e} mm", "chapa", None, "m²") for e in ("1,25", "1,6", "2", "2,5", "3,2")),
    *((f"Chapa perforada {e} mm", "chapa", None, "m²") for e in ("1,25", "1,6", "2", "2,5", "3,2")),
    # Insumos
    ("Electrodo 6013 2,5 mm", "insumo", "electrodo", "kg"),
    ("Electrodo 6013 3,25 mm", "insumo", "electrodo", "kg"),
    ("Electrodo 7018 3,25 mm", "insumo", "electrodo", "kg"),
    ("Alambre MIG 0,8 mm", "insumo", "alambre", "kg"),
    ("Alambre MIG 1,0 mm", "insumo", "alambre", "kg"),
    ("Disco de corte 115 mm", "insumo", "disco", "unidad"),
    ("Disco de corte 180 mm", "insumo", "disco", "unidad"),
    ("Disco de corte 230 mm", "insumo", "disco", "unidad"),
    ("Disco de desbaste 115 mm", "insumo", "disco", "unidad"),
    ("Disco de desbaste 180 mm", "insumo", "disco", "unidad"),
    ("Disco de desbaste 230 mm", "insumo", "disco", "unidad"),
    ("Disco flap 115 mm", "insumo", "disco", "unidad"),
    ("Pintura antióxido 1 L", "insumo", "pintura", "unidad"),
    ("Pintura antióxido 4 L", "insumo", "pintura", "unidad"),
    ("Esmalte sintético 1 L", "insumo", "pintura", "unidad"),
    ("Esmalte sintético 4 L", "insumo", "pintura", "unidad"),
    ("Thinner 1 L", "insumo", "solvente", "unidad"),
    ("Thinner 5 L", "insumo", "solvente", "unidad"),
    ('Tornillo autoperforante 1/4 x 1"', "insumo", "tornillo", "unidad"),
    ('Tornillo autoperforante 1/4 x 2"', "insumo", "tornillo", "unidad"),
    ('Tornillo Parker 8 x 1"', "insumo", "tornillo", "unidad"),
    ('Tornillo hexagonal 3/8 x 2"', "insumo", "tornillo", "unidad"),
    ("Tarugo de expansión 3/8", "insumo", "taco", "unidad"),
    ("Tarugo de expansión 1/2", "insumo", "taco", "unidad"),
    ("Taco químico (ancla) 1/2", "insumo", "taco", "unidad"),
    # Herrajes de movimiento
    ('Bisagra 3"', "herraje", "movimiento", "unidad"),
    ('Bisagra 4"', "herraje", "movimiento", "unidad"),
    ("Bisagra de planchuela soldar", "herraje", "movimiento", "unidad"),
    ("Pomela 5/8", "herraje", "movimiento", "unidad"),
    ("Pomela 3/4", "herraje", "movimiento", "unidad"),
    ("Pomela 1", "herraje", "movimiento", "unidad"),
    ("Rueda de portón 100 mm con riel", "herraje", "movimiento", "unidad"),
    ("Rueda de portón 120 mm con riel", "herraje", "movimiento", "unidad"),
    ("Rueda de portón 150 mm con riel", "herraje", "movimiento", "unidad"),
    ("Riel para portón corredizo", "herraje", "movimiento", "unidad"),
    ("Guía superior para portón corredizo", "herraje", "movimiento", "unidad"),
    ("Guía de piso", "herraje", "movimiento", "unidad"),
    ("Rodamiento para portón", "herraje", "movimiento", "unidad"),
    ("Brazo de portón batiente", "herraje", "movimiento", "unidad"),
    # Herrajes de cierre
    ("Cerradura de embutir", "herraje", "cierre", "unidad"),
    ("Cerradura de sobreponer", "herraje", "cierre", "unidad"),
    ("Cerradura para portón corredizo", "herraje", "cierre", "unidad"),
    ("Cerradura de seguridad doble paleta", "herraje", "cierre", "unidad"),
    ('Pasador 4"', "herraje", "cierre", "unidad"),
    ('Pasador 6"', "herraje", "cierre", "unidad"),
    ('Pasador 8"', "herraje", "cierre", "unidad"),
    ("Pasador de piso", "herraje", "cierre", "unidad"),
    ("Candado 40 mm", "herraje", "cierre", "unidad"),
    ("Candado 50 mm", "herraje", "cierre", "unidad"),
    ("Portacandado", "herraje", "cierre", "unidad"),
    # Herrajes de maniobra
    ("Manija de puerta", "herraje", "maniobra", "unidad"),
    ("Manija de portón", "herraje", "maniobra", "unidad"),
    ("Tirador de barra 300 mm", "herraje", "maniobra", "unidad"),
    ("Tirador de barra 600 mm", "herraje", "maniobra", "unidad"),
    ("Tirador de planchuela", "herraje", "maniobra", "unidad"),
    ("Picaporte", "herraje", "maniobra", "unidad"),
    ("Picaporte con llave", "herraje", "maniobra", "unidad"),
    ("Cerrojo manija (pomo)", "herraje", "maniobra", "unidad"),
)

ACERO_KG_DM3 = 7.85


def _kg_m(area_mm2: float) -> str:
    """kg/m = mm² · 7,85 kg/dm³ / 1000 (sin radios de esquina: aproximado)."""
    return str(Decimal(area_mm2 * ACERO_KG_DM3 / 1000).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _perfiles() -> list[tuple[str, str]]:
    """Caños y hierro macizo genéricos: (nombre, peso_kg_m, hueco)."""
    filas = []
    for lado in (20, 25, 30, 40, 50, 60):
        for e in (1.25, 1.6, 2):
            filas.append(
                (
                    f"Caño cuadrado {lado}x{lado} e={e:g} mm".replace(".", ","),
                    _kg_m(4 * e * (lado - e)),
                    True,
                )
            )
    for a, b in ((40, 20), (50, 30), (60, 40), (80, 40), (100, 50)):
        for e in (1.25, 1.6, 2):
            filas.append(
                (
                    f"Caño rectangular {a}x{b} e={e:g} mm".replace(".", ","),
                    _kg_m(2 * e * (a + b - 2 * e)),
                    True,
                )
            )
    for nombre, pulg in (('3/4"', 0.75), ('1"', 1), ('1 1/4"', 1.25), ('1 1/2"', 1.5), ('2"', 2)):
        d = pulg * 25.4
        for e in (1.25, 1.6, 2):
            filas.append(
                (
                    f"Caño redondo {nombre} e={e:g} mm".replace(".", ","),
                    _kg_m(math.pi * e * (d - e)),
                    True,
                )
            )
    for lado in (10, 12, 16, 20):
        filas.append((f"Hierro cuadrado macizo {lado}x{lado} mm", _kg_m(lado * lado), False))
    return filas


PERFILES = _perfiles()

material = sa.table(
    "material",
    sa.column("nombre", sa.String),
    sa.column("familia", sa.String),
    sa.column("subfamilia", sa.String),
    sa.column("unidad", sa.String),
    sa.column("largo_barra_m", sa.Numeric),
    sa.column("peso_kg_m", sa.Numeric),
    sa.column("hueco", sa.Boolean),
    sa.column("activo", sa.Boolean),
)


def upgrade() -> None:
    conexion = op.get_bind()
    existentes = set(conexion.scalars(sa.select(material.c.nombre)))
    nuevos = [
        {
            "nombre": n,
            "familia": f,
            "subfamilia": s,
            "unidad": u,
            "largo_barra_m": None,
            "peso_kg_m": None,
            "hueco": None,
            "activo": True,
        }
        for n, f, s, u in MATERIALES
        if n not in existentes
    ]
    nuevos += [
        {
            "nombre": n,
            "familia": "perfil",
            "subfamilia": None,
            "unidad": "barra",
            "largo_barra_m": Decimal("6.00"),
            "peso_kg_m": Decimal(peso),
            "hueco": hueco,
            "activo": True,
        }
        for n, peso, hueco in PERFILES
        if n not in existentes
    ]
    if nuevos:
        op.bulk_insert(material, nuevos)
    op.execute(
        "UPDATE material SET largo_barra_m = 6.00"
        " WHERE familia = 'perfil' AND unidad = 'barra' AND largo_barra_m IS NULL"
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM material WHERE nombre IN :nombres"
            " AND NOT EXISTS (SELECT 1 FROM lleva WHERE lleva.material_id = material.id)"
        ).bindparams(
            sa.bindparam(
                "nombres", [m[0] for m in MATERIALES] + [p[0] for p in PERFILES], expanding=True
            )
        )
    )
