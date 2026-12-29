"""Caso de uso: calcular el factor de analogía de un ítem.

Capa application: une lo que llega por la API con el algoritmo del dominio. No conoce
FastAPI ni la base: si el pedido no trae historial, lo pide a `buscar_historial`, que la API
conecta con la base. Se puede llamar igual desde un test, un script o la API.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from app.domain.knn import VERSION_MODELO, Config, estimar_factor

# Configuración de cada versión del modelo. Backend guarda solo `version_modelo`, así que
# acá queda registrado con qué k, topes y pesos se calculó cada estimación.
# Al cambiar algo de Config: versión nueva acá y en VERSION_MODELO (domain/knn.py).
CONFIGURACIONES: dict[str, Config] = {VERSION_MODELO: Config()}

BuscarHistorial = Callable[[Mapping[str, Any]], Sequence[Mapping[str, Any]]]


class PedidoInvalido(ValueError):
    """El pedido no se puede procesar (la API lo devuelve como 422)."""


def calcular_factor(
    item: Mapping[str, Any],
    historial: Sequence[Mapping[str, Any]] | None,
    buscar_historial: BuscarHistorial | None = None,
) -> dict[str, Any]:
    """`historial` None (no vino en el pedido): se busca con `buscar_historial`."""
    if not item.get("tipo_trabajo"):
        raise PedidoInvalido("El ítem necesita 'tipo_trabajo'.")
    if historial is None:
        historial = buscar_historial(item) if buscar_historial is not None else []
    return estimar_factor(item, historial, CONFIGURACIONES[VERSION_MODELO])
