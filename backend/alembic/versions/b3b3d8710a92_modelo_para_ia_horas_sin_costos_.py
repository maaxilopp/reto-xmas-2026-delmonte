"""modelo para IA: horas sin costos, caracteristicas y versiones

- Sin costos: se van rol.valor_hora, detalle.valor_hora/costo y estimacion.total_mano_obra;
  entra estimacion.total_horas.
- Ítem: caracteristicas (JSONB), n_cortes, tipo_cordon, tercerizado como lista,
  registro_completo y valores cerrados.
- Estimación: tipo (original/retroactiva), es_definitiva, version_reglas, version_modelo.
- Detalle: horas_min, horas_max y metodo. Registro de horas: es_medido.
- regla_tiempo.condicion con formato fijo. tipo_trabajo.codigo.

Revision ID: b3b3d8710a92
Revises: 034be9ba4610
Create Date: 2026-12-09 15:20:01.860638

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b3b3d8710a92"
down_revision: str | Sequence[str] | None = "034be9ba4610"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Valores copiados como texto (no importados): si después cambia app/domain/valores.py,
# esta migración no cambia; el cambio va en una migración nueva.
_PROCESO = "'electrodo', 'mig', 'tig'"
_CORDON = "'continuo', 'intermitente', 'puntos'"
_TERMINACION = "'sin_terminacion', 'antioxido', 'esmalte', 'antioxido_esmalte', 'galvanizado'"
_TERCERIZADO = "'plegado', 'curvado', 'cilindrado'"
CONDICION_REGEX = (
    r"^[a-z_]+(=|!=|<=|>=|<|>)[a-z0-9_.|]+( *; *[a-z_]+(=|!=|<=|>=|<|>)[a-z0-9_.|]+)*$"
)

_RANGO = (
    "(horas_min IS NULL AND horas_max IS NULL) OR "
    "(horas_min IS NOT NULL AND horas_max IS NOT NULL "
    "AND horas_min >= 0 AND horas_max >= 0 AND horas_min <= horas_max)"
)
_ITEM_NO_NEGATIVOS = (
    "COALESCE(ancho_m, 0) >= 0"
    " AND COALESCE(alto_m, 0) >= 0 AND COALESCE(altura_colocacion_m, 0) >= 0"
    " AND COALESCE(peso_kg, 0) >= 0 AND COALESCE(metros_perfil, 0) >= 0"
    " AND COALESCE(cantidad_barras, 0) >= 0 AND COALESCE(m2_chapa, 0) >= 0"
    " AND COALESCE(superficie_m2, 0) >= 0 AND COALESCE(n_cortes, 0) >= 0"
    " AND COALESCE(perforaciones, 0) >= 0 AND COALESCE(uniones, 0) >= 0"
    " AND COALESCE(metros_soldadura, 0) >= 0 AND COALESCE(cant_herrajes, 0) >= 0"
    " AND COALESCE(anclajes, 0) >= 0"
)


def _not_null_con_default(tabla: str, columna: sa.Column, default: str) -> None:
    """Agrega una columna NOT NULL aunque la tabla tenga filas, y le saca el default."""
    columna.server_default = sa.text(default)
    op.add_column(tabla, columna)
    op.alter_column(tabla, columna.name, server_default=None)


def upgrade() -> None:
    # Constraints que nombran columnas que se van: se sacan antes y se vuelven a crear.
    op.drop_constraint(op.f("ck_item_datos_no_negativos"), "item", type_="check")
    op.drop_constraint(
        op.f("ck_detalle_estimacion_valores_no_negativos"), "detalle_estimacion", type_="check"
    )
    op.drop_constraint(op.f("ck_estimacion_total_no_negativo"), "estimacion", type_="check")

    # 1. Sin costos
    op.drop_column("rol", "valor_hora")
    op.drop_column("detalle_estimacion", "valor_hora")
    op.drop_column("detalle_estimacion", "costo")
    op.drop_column("estimacion", "total_mano_obra")
    _not_null_con_default(
        "estimacion", sa.Column("total_horas", sa.Numeric(10, 2), nullable=False), "0"
    )
    op.create_check_constraint(
        op.f("ck_estimacion_total_no_negativo"), "estimacion", "total_horas >= 0"
    )

    # 2. Ítem
    op.drop_column("item", "movimiento")
    op.drop_column("item", "cantidad_hojas")
    op.alter_column("item", "cortes", new_column_name="n_cortes")
    op.add_column(
        "item",
        sa.Column(
            "caracteristicas",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("item", sa.Column("tipo_cordon", sa.String(20), nullable=True))
    op.alter_column("item", "terminacion", existing_type=sa.String(40), type_=sa.String(30))
    op.drop_column("item", "tercerizado")
    op.add_column(
        "item",
        sa.Column(
            "tercerizado",
            postgresql.ARRAY(sa.String(20)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.add_column(
        "item",
        sa.Column(
            "registro_completo", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_check_constraint(op.f("ck_item_datos_no_negativos"), "item", _ITEM_NO_NEGATIVOS)
    op.create_check_constraint(
        op.f("ck_item_caracteristicas_objeto"), "item", "jsonb_typeof(caracteristicas) = 'object'"
    )

    # 3. Estimación: original / retroactiva y versiones
    _not_null_con_default(
        "estimacion", sa.Column("tipo", sa.String(20), nullable=False), "'original'"
    )
    op.add_column(
        "estimacion",
        sa.Column("es_definitiva", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    _not_null_con_default(
        "estimacion", sa.Column("version_reglas", sa.String(30), nullable=False), "'v1'"
    )
    op.add_column("estimacion", sa.Column("version_modelo", sa.String(60), nullable=True))
    op.create_check_constraint(
        op.f("ck_estimacion_tipo_valido"), "estimacion", "tipo IN ('original', 'retroactiva')"
    )
    op.create_index(
        "uq_estimacion_definitiva",
        "estimacion",
        ["calculo_id"],
        unique=True,
        postgresql_where=sa.text("es_definitiva AND tipo = 'original'"),
    )

    # 4. Detalle: rango y método por fila
    op.add_column("detalle_estimacion", sa.Column("horas_min", sa.Numeric(10, 2)))
    op.add_column("detalle_estimacion", sa.Column("horas_max", sa.Numeric(10, 2)))
    _not_null_con_default(
        "detalle_estimacion", sa.Column("metodo", sa.String(20), nullable=False), "'reglas'"
    )
    op.create_check_constraint(
        op.f("ck_detalle_estimacion_valores_no_negativos"),
        "detalle_estimacion",
        "horas_reglas >= 0 AND horas_sugeridas >= 0 AND COALESCE(horas_ajustadas, 0) >= 0"
        " AND COALESCE(factor_analogia, 1) > 0",
    )
    op.create_check_constraint(
        op.f("ck_detalle_estimacion_metodo_valido"),
        "detalle_estimacion",
        "metodo IN ('reglas', 'reglas_knn')",
    )
    op.create_check_constraint(
        op.f("ck_detalle_estimacion_rango_coherente"), "detalle_estimacion", _RANGO
    )

    # 5. Registro de horas
    op.add_column(
        "registro_horas",
        sa.Column("es_medido", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )

    # 6. Valores cerrados y condición con formato fijo
    op.create_check_constraint(
        op.f("ck_item_proceso_soldadura_valido"),
        "item",
        f"proceso_soldadura IS NULL OR proceso_soldadura IN ({_PROCESO})",
    )
    op.create_check_constraint(
        op.f("ck_item_tipo_cordon_valido"),
        "item",
        f"tipo_cordon IS NULL OR tipo_cordon IN ({_CORDON})",
    )
    op.create_check_constraint(
        op.f("ck_item_terminacion_valido"),
        "item",
        f"terminacion IS NULL OR terminacion IN ({_TERMINACION})",
    )
    op.create_check_constraint(
        op.f("ck_item_tercerizado_valido"),
        "item",
        f"tercerizado <@ ARRAY[{_TERCERIZADO}]::varchar[]",
    )
    op.create_check_constraint(
        op.f("ck_regla_tiempo_condicion_formato"),
        "regla_tiempo",
        f"condicion IS NULL OR condicion ~ '{CONDICION_REGEX}'",
    )

    # tipo_trabajo.codigo: para las condiciones y las características por tipo.
    op.add_column("tipo_trabajo", sa.Column("codigo", sa.String(30), nullable=True))
    op.execute(
        "UPDATE tipo_trabajo SET codigo = lower(regexp_replace(nombre, '[^a-zA-Z0-9]+', '_', 'g'))"
    )
    op.alter_column("tipo_trabajo", "codigo", nullable=False)
    op.create_unique_constraint(op.f("uq_tipo_trabajo_codigo"), "tipo_trabajo", ["codigo"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_tipo_trabajo_codigo"), "tipo_trabajo", type_="unique")
    op.drop_column("tipo_trabajo", "codigo")
    op.drop_constraint(op.f("ck_regla_tiempo_condicion_formato"), "regla_tiempo", type_="check")

    op.drop_column("registro_horas", "es_medido")

    op.drop_constraint(
        op.f("ck_detalle_estimacion_rango_coherente"), "detalle_estimacion", type_="check"
    )
    op.drop_constraint(
        op.f("ck_detalle_estimacion_metodo_valido"), "detalle_estimacion", type_="check"
    )
    op.drop_constraint(
        op.f("ck_detalle_estimacion_valores_no_negativos"), "detalle_estimacion", type_="check"
    )
    op.drop_column("detalle_estimacion", "metodo")
    op.drop_column("detalle_estimacion", "horas_max")
    op.drop_column("detalle_estimacion", "horas_min")
    _not_null_con_default(
        "detalle_estimacion", sa.Column("valor_hora", sa.Numeric(14, 2), nullable=False), "0"
    )
    _not_null_con_default(
        "detalle_estimacion", sa.Column("costo", sa.Numeric(14, 2), nullable=False), "0"
    )
    op.create_check_constraint(
        op.f("ck_detalle_estimacion_valores_no_negativos"),
        "detalle_estimacion",
        "horas_reglas >= 0 AND horas_sugeridas >= 0 AND COALESCE(horas_ajustadas, 0) >= 0"
        " AND COALESCE(factor_analogia, 1) > 0 AND valor_hora >= 0 AND costo >= 0",
    )

    op.drop_index("uq_estimacion_definitiva", table_name="estimacion")
    op.drop_constraint(op.f("ck_estimacion_tipo_valido"), "estimacion", type_="check")
    op.drop_constraint(op.f("ck_estimacion_total_no_negativo"), "estimacion", type_="check")
    for col in ("version_modelo", "version_reglas", "es_definitiva", "tipo", "total_horas"):
        op.drop_column("estimacion", col)
    _not_null_con_default(
        "estimacion", sa.Column("total_mano_obra", sa.Numeric(14, 2), nullable=False), "0"
    )
    op.create_check_constraint(
        op.f("ck_estimacion_total_no_negativo"), "estimacion", "total_mano_obra >= 0"
    )

    for ck in (
        "tercerizado_valido",
        "terminacion_valido",
        "tipo_cordon_valido",
        "proceso_soldadura_valido",
        "caracteristicas_objeto",
        "datos_no_negativos",
    ):
        op.drop_constraint(op.f(f"ck_item_{ck}"), "item", type_="check")
    op.drop_column("item", "registro_completo")
    op.drop_column("item", "tercerizado")
    op.add_column("item", sa.Column("tercerizado", sa.Text(), nullable=True))
    op.alter_column("item", "terminacion", existing_type=sa.String(30), type_=sa.String(40))
    op.drop_column("item", "tipo_cordon")
    op.drop_column("item", "caracteristicas")
    op.alter_column("item", "n_cortes", new_column_name="cortes")
    op.add_column("item", sa.Column("cantidad_hojas", sa.Integer(), nullable=True))
    op.add_column("item", sa.Column("movimiento", sa.String(30), nullable=True))
    op.create_check_constraint(
        op.f("ck_item_datos_no_negativos"),
        "item",
        "COALESCE(cantidad_hojas, 0) >= 0 AND " + _ITEM_NO_NEGATIVOS.replace("n_cortes", "cortes"),
    )

    _not_null_con_default("rol", sa.Column("valor_hora", sa.Numeric(14, 2), nullable=False), "0")
