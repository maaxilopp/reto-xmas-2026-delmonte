"""Reglas de corte según hueco/macizo y parámetro del peso en el traslado (backend #10).

Valores a validar con el cliente: el corte de caño hueco lleva el 70 % de los minutos por unidad del
corte actual (la preparación no cambia), y el traslado suma 10 % por tonelada.
Las dos reglas nuevas se excluyen entre sí (`proporcion_hueco>=0.5` / `<0.5`), así el Core
no encuentra dos reglas de corte aplicables al mismo ítem.
"""

import sqlalchemy as sa

from alembic import op

revision = "20261211_01"
down_revision = "f1c8a27d5b36"
branch_labels = None
depends_on = None

COND_HUECO = "proporcion_hueco>=0.5"
COND_MACIZO = "proporcion_hueco<0.5"
PARAMETRO = (
    "traslado_factor_peso_por_tonelada",
    "0.10",
    "Recargo del traslado por tonelada de peso (a validar con el cliente)",
)

reglas = sa.table(
    "regla_tiempo",
    sa.column("id", sa.Integer),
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
tareas = sa.table("tarea", sa.column("id", sa.Integer), sa.column("nombre", sa.String))
parametros = sa.table(
    "parametro",
    sa.column("clave", sa.String),
    sa.column("valor", sa.String),
    sa.column("descripcion", sa.Text),
)


def _corte_sin_condicion():
    corte = sa.select(tareas.c.id).where(tareas.c.nombre == "corte")
    return (
        reglas.c.tarea_id.in_(corte),
        reglas.c.se_cuenta_por == "n_cortes",
        reglas.c.condicion.is_(None),
    )


def upgrade() -> None:
    conexion = op.get_bind()
    vigente = conexion.execute(
        sa.select(reglas).where(*_corte_sin_condicion(), reglas.c.activa).order_by(reglas.c.id)
    ).first()
    if vigente is not None:
        for condicion, factor in ((COND_HUECO, 0.7), (COND_MACIZO, 1)):
            conexion.execute(
                sa.insert(reglas).values(
                    tarea_id=vigente.tarea_id,
                    se_cuenta_por="n_cortes",
                    condicion=condicion,
                    preparacion_min=vigente.preparacion_min,
                    min_oficial=vigente.min_oficial * sa.literal(factor),
                    min_medio_oficial=vigente.min_medio_oficial * sa.literal(factor),
                    min_peon=vigente.min_peon * sa.literal(factor),
                    activa=True,
                    estado_medicion="a validar",
                )
            )
        conexion.execute(sa.update(reglas).where(reglas.c.id == vigente.id).values(activa=False))
    existe = conexion.execute(
        sa.select(parametros.c.clave).where(parametros.c.clave == PARAMETRO[0])
    ).first()
    if existe is None:
        conexion.execute(
            sa.insert(parametros).values(
                clave=PARAMETRO[0], valor=PARAMETRO[1], descripcion=PARAMETRO[2]
            )
        )


def downgrade() -> None:
    conexion = op.get_bind()
    conexion.execute(sa.delete(parametros).where(parametros.c.clave == PARAMETRO[0]))
    corte = sa.select(tareas.c.id).where(tareas.c.nombre == "corte")
    conexion.execute(
        sa.delete(reglas).where(
            reglas.c.tarea_id.in_(corte), reglas.c.condicion.in_([COND_HUECO, COND_MACIZO])
        )
    )
    # Vuelve a activar la regla sin condición que se desactivó (la de menor id).
    primera = sa.select(sa.func.min(reglas.c.id)).where(*_corte_sin_condicion()).scalar_subquery()
    conexion.execute(sa.update(reglas).where(reglas.c.id == primera).values(activa=True))
