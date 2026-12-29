"""Agrega el estado de medición y carga las reglas y los parámetros iniciales."""

import sqlalchemy as sa

from alembic import op

revision = "20261208_01"
down_revision = "b3b3d8710a92"
branch_labels = None
depends_on = None

TAREAS = [
    ("corte", "taller"),
    ("soldadura", "taller"),
    ("pintura", "pintura"),
    ("traslado", "traslado"),
    ("herrajes", "taller"),
]

# Son números de ejemplo, no mediciones del cliente. estado_medicion los marca "a validar".
# `se_cuenta_por` usa los campos que el determinista sabe leer (ver CAMPOS_CONTABLES) y
# `condicion` el formato campo=valor; vacía = la regla se aplica siempre.
REGLAS = [
    ("corte", "n_cortes", None, 10, 3, 0, 0, True),
    ("soldadura", "uniones", "proceso_soldadura=electrodo|tig", 15, 5, 0, 0, True),
    ("soldadura", "uniones", "proceso_soldadura=mig", 15, 6.5, 0, 0, True),
    # Se cuenta por uniones O por metros: las de metros arrancan inactivas para no sumar dos veces.
    ("soldadura", "metros_soldadura", "proceso_soldadura=electrodo|tig", 15, 12, 0, 0, False),
    ("soldadura", "metros_soldadura", "proceso_soldadura=mig", 15, 15.6, 0, 0, False),
    ("pintura", "superficie_m2", None, 10, 0, 8, 0, True),
    ("traslado", "km", None, 10, 0, 0, 5, True),
    ("herrajes", "cant_herrajes", None, 0, 6, 0, 0, True),
]

# Configuración global que usan el backend y el determinista. Sale de
# `catalogos/parametros.csv` del equipo de IA. Los del k-NN no van: los maneja el módulo de IA.
PARAMETROS = [
    ("margen_error_pct", "10", "Margen sobre las horas (el cliente: 5-10 %)"),
    ("horas_por_jornal", "9", "Horas por jornal, para pasar jornales a horas"),
    ("curva_aprendizaje", "0.9", "Al duplicar la cantidad, la unidad lleva el 90 % del tiempo"),
    ("factor_complejidad_sencillo", "0.85", "Factor para un ítem sencillo"),
    ("factor_complejidad_intermedio", "1.0", "Factor para un ítem intermedio"),
    ("factor_complejidad_complejo", "1.3", "Factor para un ítem complejo"),
]


def _ids_tareas(connection, crear: bool) -> dict[str, int]:
    tareas = sa.table(
        "tarea",
        sa.column("id", sa.Integer),
        sa.column("nombre", sa.String),
        sa.column("rubro", sa.String),
        sa.column("activa", sa.Boolean),
    )
    ids = {
        row.nombre: row.id
        for row in connection.execute(sa.select(tareas.c.id, tareas.c.nombre)).all()
    }
    if crear:
        for nombre, rubro in TAREAS:
            if nombre not in ids:
                ids[nombre] = connection.execute(
                    sa.insert(tareas)
                    .values(nombre=nombre, rubro=rubro, activa=True)
                    .returning(tareas.c.id)
                ).scalar_one()
    return ids


def _tabla_reglas():
    return sa.table(
        "regla_tiempo",
        sa.column("tarea_id", sa.Integer),
        sa.column("se_cuenta_por", sa.String),
        sa.column("condicion", sa.Text),
        sa.column("preparacion_min", sa.Numeric),
        sa.column("min_oficial", sa.Numeric),
        sa.column("min_medio_oficial", sa.Numeric),
        sa.column("min_peon", sa.Numeric),
        sa.column("activa", sa.Boolean),
        sa.column("estado_medicion", sa.String),
    )


def _tabla_parametros():
    return sa.table(
        "parametro",
        sa.column("clave", sa.String),
        sa.column("valor", sa.String),
        sa.column("descripcion", sa.Text),
    )


def upgrade() -> None:
    op.add_column(
        "regla_tiempo",
        sa.Column("estado_medicion", sa.String(30), server_default="a validar", nullable=False),
    )
    connection = op.get_bind()
    ids = _ids_tareas(connection, crear=True)

    reglas = _tabla_reglas()
    for tarea, campo, condicion, prep, oficial, medio, peon, activa in REGLAS:
        connection.execute(
            sa.insert(reglas).values(
                tarea_id=ids[tarea],
                se_cuenta_por=campo,
                condicion=condicion,
                preparacion_min=prep,
                min_oficial=oficial,
                min_medio_oficial=medio,
                min_peon=peon,
                activa=activa,
                estado_medicion="a validar",
            )
        )

    parametros = _tabla_parametros()
    existentes = set(connection.execute(sa.select(parametros.c.clave)).scalars())
    for clave, valor, descripcion in PARAMETROS:
        if clave not in existentes:
            connection.execute(
                sa.insert(parametros).values(clave=clave, valor=valor, descripcion=descripcion)
            )


def downgrade() -> None:
    connection = op.get_bind()
    ids = _ids_tareas(connection, crear=False)

    reglas = _tabla_reglas()
    for tarea, campo, condicion, prep, oficial, medio, peon, activa in REGLAS:
        tarea_id = ids.get(tarea)
        if tarea_id is None:
            continue
        filtros = [
            reglas.c.tarea_id == tarea_id,
            reglas.c.se_cuenta_por == campo,
            reglas.c.preparacion_min == prep,
            reglas.c.min_oficial == oficial,
            reglas.c.min_medio_oficial == medio,
            reglas.c.min_peon == peon,
            reglas.c.activa == activa,
        ]
        if condicion is None:
            filtros.append(reglas.c.condicion.is_(None))
        else:
            filtros.append(reglas.c.condicion == condicion)
        connection.execute(sa.delete(reglas).where(*filtros))

    parametros = _tabla_parametros()
    connection.execute(
        sa.delete(parametros).where(parametros.c.clave.in_([clave for clave, _, _ in PARAMETROS]))
    )
    op.drop_column("regla_tiempo", "estado_medicion")
