"""Historial del k-NN leído de la base, igual que lo arma el backend para mandarlo.

Réplica de `HistorialRepositorio.comparables` y `datos_del_item` del backend
(`app/infrastructure/db/repositorios/historial.py` y `app/application/estimar_calculo.py`).
Si el backend cambia cómo elige o arma el historial, hay que cambiarlo acá también.

Solo lee. A diferencia del backend, no genera la estimación retroactiva de las obras que no la
tienen (eso escribe en la base y llama al módulo determinista): esos ítems quedan afuera.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.proporcion_hueco import PerfilParaHueco, calcular_proporcion_hueco

# Campos del ítem que manda el backend, con el mismo nombre. Los vacíos no van.
CAMPOS_DEL_ITEM = (
    "cantidad",
    "ancho_m",
    "alto_m",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "uniones",
    "metros_soldadura",
    "cant_herrajes",
    "anclajes",
    "complejidad",
    "proceso_soldadura",
    "tipo_cordon",
    "terminacion",
    "tercerizado",
    "lleva_colocacion",
    "altura_colocacion_m",
    "caracteristicas",
)
COMPLEJIDAD = ("sencillo", "intermedio", "complejo")  # el k-NN la recibe como 1, 2 o 3

_ITEMS = f"""
    SELECT i.id, i.calculo_id, tt.codigo AS tipo_trabajo, {", ".join(f"i.{c}" for c in CAMPOS_DEL_ITEM)}
    FROM item i
    JOIN calculo c ON c.id = i.calculo_id
    JOIN tipo_trabajo tt ON tt.id = i.tipo_trabajo_id
    WHERE c.estado = 'terminado'
      AND i.registro_completo IS TRUE
      AND tt.codigo = :tipo_trabajo
      AND c.id <> COALESCE((SELECT calculo_id FROM item WHERE id = :item_id), -1)
    ORDER BY i.id
"""  # noqa: E501
_PERFILES = """
    SELECT l.item_id, l.cantidad, m.unidad, m.hueco, m.largo_barra_m
    FROM lleva l
    JOIN material m ON m.id = l.material_id
    WHERE l.item_id = ANY(:ids)
"""
_HORAS_REALES = """
    SELECT item_id, SUM(horas) AS horas
    FROM registro_horas
    WHERE item_id = ANY(:ids)
    GROUP BY item_id
"""
# La retroactiva más nueva de cada obra: las horas por reglas de hoy, sin margen.
_HORAS_REGLAS = """
    SELECT d.item_id, SUM(d.horas_reglas) AS horas
    FROM detalle_estimacion d
    WHERE d.estimacion_id IN (
        SELECT MAX(id) FROM estimacion WHERE tipo = 'retroactiva' GROUP BY calculo_id
    )
      AND d.item_id = ANY(:ids)
    GROUP BY d.item_id
"""


def _numero(valor: Any) -> Any:
    return float(valor) if isinstance(valor, Decimal) else valor


def datos_del_item(fila: Mapping[str, Any], perfiles: list[PerfilParaHueco]) -> dict[str, Any]:
    """El ítem como lo manda el backend a la IA (`_datos_para_ia`)."""
    datos: dict[str, Any] = {"id": fila["id"], "tipo_trabajo": fila["tipo_trabajo"]}
    for campo in CAMPOS_DEL_ITEM:
        valor = fila.get(campo)
        if valor is not None and valor != [] and valor != {}:
            datos[campo] = _numero(valor)
    # Sin perfiles con dato de hueco se asume macizo (0), como en el backend.
    proporcion = calcular_proporcion_hueco(perfiles)
    datos["proporcion_hueco"] = float(proporcion) if proporcion is not None else 0.0
    if datos.get("complejidad") in COMPLEJIDAD:
        datos["complejidad"] = COMPLEJIDAD.index(datos["complejidad"]) + 1
    return datos


class LectorHistorialDb:
    """Ítems de obras terminadas del mismo tipo de trabajo, con horas reales y por reglas."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def historial(self, item: Mapping[str, Any]) -> list[dict[str, Any]]:
        # Primera sentencia de la transacción: la base rechaza cualquier escritura.
        self.db.execute(text("SET TRANSACTION READ ONLY"))
        item_id = item.get("id")
        # Se excluye la obra del ítem a estimar (el `id` es el del ítem en la base).
        if not isinstance(item_id, int) or isinstance(item_id, bool):
            item_id = None
        filas = (
            self.db.execute(
                text(_ITEMS), {"tipo_trabajo": item.get("tipo_trabajo"), "item_id": item_id}
            )
            .mappings()
            .all()
        )
        if not filas:
            return []

        ids = [f["id"] for f in filas]
        perfiles: dict[int, list[PerfilParaHueco]] = {}
        for p in self.db.execute(text(_PERFILES), {"ids": ids}).mappings():
            perfiles.setdefault(p["item_id"], []).append(
                PerfilParaHueco(p["cantidad"], p["unidad"], p["hueco"], p["largo_barra_m"])
            )
        reales = dict(self.db.execute(text(_HORAS_REALES), {"ids": ids}).all())
        reglas = dict(self.db.execute(text(_HORAS_REGLAS), {"ids": ids}).all())

        historial = []
        for fila in filas:
            horas_reales = reales.get(fila["id"]) or Decimal(0)
            horas_reglas = reglas.get(fila["id"])  # None: la obra no tiene retroactiva
            # Como el backend: sin las dos horas mayores que cero, el ítem no se manda.
            if not horas_reglas or horas_reglas <= 0 or horas_reales <= 0:
                continue
            historial.append(
                {
                    "item": datos_del_item(fila, perfiles.get(fila["id"], [])),
                    "horas_reales": float(horas_reales),
                    "horas_reglas": float(horas_reglas),
                }
            )
        return historial
