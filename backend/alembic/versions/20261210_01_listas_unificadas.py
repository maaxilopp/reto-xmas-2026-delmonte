"""listas unificadas con el equipo de IA (#41)

Cambia los CHECK de tipo_cordon, terminacion y tercerizado, y convierte los datos que ya
existen (columnas y `caracteristicas`) con un mapeo explícito viejo -> nuevo.

Sin equivalente exacto se elige el valor más cercano:
- tipo_cordon: intermitente -> puntos.
- terminacion: esmalte -> antioxido_esmalte.
- puerta.movimiento: basculante -> batiente (la puerta ya no tiene basculante).
- tipo_escalon -> tipo_escalones: chapa_plegada y chapa_semilla -> chapa_labrada;
  madera y hormigon -> otro.
- ramas -> tramos; tipo_zanca: upn -> pnc, planchuela -> plancha.
- tipo_hoja ciega_chapa_simple -> ciega; ciega_chapa_doble -> ciega + chapa_doble=true.

Revision ID: 20261210_01
Revises: f1a8b3c5d702
Create Date: 2026-12-10 22:00:00

"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261210_01"
down_revision: str | Sequence[str] | None = "f1a8b3c5d702"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _lista(valores: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


CORDON_VIEJO = ("continuo", "intermitente", "puntos")
CORDON_NUEVO = ("puntos", "cordon_continuo", "todo_el_contorno")
TERMINACION_VIEJA = ("sin_terminacion", "antioxido", "esmalte", "antioxido_esmalte", "galvanizado")
TERMINACION_NUEVA = ("sin_terminacion", "antioxido", "antioxido_esmalte", "galvanizado_afuera")
TERCERIZADO_VIEJO = ("plegado", "curvado", "cilindrado")
TERCERIZADO_NUEVO = (
    "corte_perforado",
    "plegado",
    "curvado",
    "cilindrado",
    "galvanizado",
    "motor",
    "otro",
)

# Valores de columna: viejo -> nuevo (los que no figuran quedan igual)
CORDON = {"continuo": "cordon_continuo", "intermitente": "puntos"}
TERMINACION = {"esmalte": "antioxido_esmalte", "galvanizado": "galvanizado_afuera"}
# Al volver atrás: nuevo -> viejo. En tercerizado lo que no existía antes se quita.
CORDON_ATRAS = {"cordon_continuo": "continuo", "todo_el_contorno": "continuo"}
TERMINACION_ATRAS = {"galvanizado_afuera": "galvanizado"}

# caracteristicas, por tipo: clave vieja -> (clave nueva, {valor viejo: valor nuevo})
RENOMBRES = {
    "escalera": {
        "ramas": ("tramos", {}),
        "tipo_escalon": (
            "tipo_escalones",
            {
                "chapa_plegada": "chapa_labrada",
                "chapa_semilla": "chapa_labrada",
                "madera": "otro",
                "hormigon": "otro",
            },
        ),
        "tipo_zanca": ("tipo_zanca", {"upn": "pnc", "planchuela": "plancha"}),
    },
    "baranda": {"orientacion": ("inclinacion", {}), "divisiones": ("tipo_panel", {})},
}
HOJA = {"ciega_chapa_simple": "ciega", "ciega_chapa_doble": "ciega"}
# Claves que existían antes, para quitar las nuevas al volver atrás.
CLAVES_VIEJAS = {
    "porton": {"movimiento", "cantidad_hojas", "tipo_hoja"},
    "puerta": {"movimiento", "cantidad_hojas", "tipo_hoja"},
    "escalera": {"escalones", "ramas", "descansos", "tipo_escalon", "tipo_zanca"},
    "baranda": {"orientacion", "divisiones"},
    "alero": {"forma"},
}
# Al volver atrás: valores nuevos sin equivalente exacto -> el más cercano de los viejos.
ESCALONES_ATRAS = {
    "chapa_labrada": "chapa_semilla",
    "metal_desplegado": "chapa_plegada",
    "otro": "hormigon",
}
ZANCA_ATRAS = {"plancha": "planchuela"}  # pnc y tubo ya existían


def _subir(tipo: str, c: dict) -> dict:
    nuevo = {}
    for clave, valor in c.items():
        clave_n, valores = RENOMBRES.get(tipo, {}).get(clave, (clave, {}))
        nuevo[clave_n] = valores.get(valor, valor)
    if tipo in ("porton", "puerta") and nuevo.get("tipo_hoja") in HOJA:
        if nuevo["tipo_hoja"] == "ciega_chapa_doble":
            nuevo["chapa_doble"] = True
        nuevo["tipo_hoja"] = "ciega"
    if tipo == "puerta" and nuevo.get("movimiento") == "basculante":
        nuevo["movimiento"] = "batiente"
    return nuevo


def _bajar(tipo: str, c: dict) -> dict:
    inverso = {nueva: (vieja, {}) for vieja, (nueva, _) in RENOMBRES.get(tipo, {}).items()}
    nuevo = {}
    for clave, valor in c.items():
        clave_v, valores = inverso.get(clave, (clave, {}))
        nuevo[clave_v] = valores.get(valor, valor)
    if "tipo_escalon" in nuevo:
        nuevo["tipo_escalon"] = ESCALONES_ATRAS.get(nuevo["tipo_escalon"], nuevo["tipo_escalon"])
    if "tipo_zanca" in nuevo:
        nuevo["tipo_zanca"] = ZANCA_ATRAS.get(nuevo["tipo_zanca"], nuevo["tipo_zanca"])
    if tipo in ("porton", "puerta") and nuevo.get("tipo_hoja") == "ciega":
        nuevo["tipo_hoja"] = "ciega_chapa_doble" if c.get("chapa_doble") else "ciega_chapa_simple"
    return {k: v for k, v in nuevo.items() if k in CLAVES_VIEJAS.get(tipo, set())}


def _convertir_caracteristicas(conversion) -> None:
    conn = op.get_bind()
    filas = conn.execute(
        sa.text(
            "SELECT i.id, t.codigo, i.caracteristicas FROM item i"
            " JOIN tipo_trabajo t ON t.id = i.tipo_trabajo_id WHERE i.caracteristicas <> '{}'"
        )
    ).all()
    for id_item, tipo, caracteristicas in filas:
        conn.execute(
            sa.text("UPDATE item SET caracteristicas = CAST(:c AS jsonb) WHERE id = :id"),
            {"c": json.dumps(conversion(tipo, caracteristicas)), "id": id_item},
        )


def _mapear(columna: str, mapa: dict[str, str]) -> None:
    for origen, destino in mapa.items():
        op.execute(
            sa.text(f"UPDATE item SET {columna} = :d WHERE {columna} = :o").bindparams(
                d=destino, o=origen
            )
        )


def upgrade() -> None:
    # Se sueltan los CHECK viejos antes de convertir: "continuo" -> "cordon_continuo" los rompería.
    for columna in ("tipo_cordon", "terminacion", "tercerizado"):
        op.drop_constraint(op.f(f"ck_item_{columna}_valido"), "item", type_="check")
    # El orden importa: "galvanizado" de terminacion se renombra sin pisar nada de tercerizado.
    _mapear("tipo_cordon", CORDON)
    _mapear("terminacion", TERMINACION)
    _convertir_caracteristicas(_subir)
    op.create_check_constraint(
        op.f("ck_item_tipo_cordon_valido"),
        "item",
        f"tipo_cordon IS NULL OR tipo_cordon IN ({_lista(CORDON_NUEVO)})",
    )
    op.create_check_constraint(
        op.f("ck_item_terminacion_valido"),
        "item",
        f"terminacion IS NULL OR terminacion IN ({_lista(TERMINACION_NUEVA)})",
    )
    op.create_check_constraint(
        op.f("ck_item_tercerizado_valido"),
        "item",
        f"tercerizado <@ ARRAY[{_lista(TERCERIZADO_NUEVO)}]::varchar[]",
    )


def downgrade() -> None:
    for columna in ("tipo_cordon", "terminacion", "tercerizado"):
        op.drop_constraint(op.f(f"ck_item_{columna}_valido"), "item", type_="check")
    _mapear("tipo_cordon", CORDON_ATRAS)
    # "puntos" y "cordon_continuo" ya existían; "todo_el_contorno" pasa a "continuo".
    _mapear("terminacion", TERMINACION_ATRAS)
    # tercerizado: los valores que no existían antes se quitan del arreglo.
    op.execute(
        sa.text(
            "UPDATE item SET tercerizado = ARRAY("
            " SELECT v FROM unnest(tercerizado) AS v WHERE v = ANY(:viejos))"
        ).bindparams(sa.bindparam("viejos", list(TERCERIZADO_VIEJO), type_=sa.ARRAY(sa.String)))
    )
    _convertir_caracteristicas(_bajar)
    op.create_check_constraint(
        op.f("ck_item_tipo_cordon_valido"),
        "item",
        f"tipo_cordon IS NULL OR tipo_cordon IN ({_lista(CORDON_VIEJO)})",
    )
    op.create_check_constraint(
        op.f("ck_item_terminacion_valido"),
        "item",
        f"terminacion IS NULL OR terminacion IN ({_lista(TERMINACION_VIEJA)})",
    )
    op.create_check_constraint(
        op.f("ck_item_tercerizado_valido"),
        "item",
        f"tercerizado <@ ARRAY[{_lista(TERCERIZADO_VIEJO)}]::varchar[]",
    )
