"""Proporción de caño hueco de un ítem. Copia de `app/domain/proporcion_hueco.py` del backend:
el historial leído de la base tiene que armarse igual que el ítem que manda el backend."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class PerfilParaHueco:
    cantidad: Decimal
    unidad: str
    hueco: bool | None  # None = el material no tiene el dato (chapa, herraje, perfil sin cargar)
    largo_barra_m: Decimal | None = None


def _metros(p: PerfilParaHueco) -> Decimal | None:
    unidad = (p.unidad or "").strip().lower()
    if unidad in {"m", "metro", "metros"}:
        return p.cantidad
    if unidad in {"barra", "barras"} and p.largo_barra_m is not None:
        return p.cantidad * p.largo_barra_m
    return None


def calcular_proporcion_hueco(perfiles: list[PerfilParaHueco]) -> Decimal | None:
    """Fracción (0 a 1) de caño hueco entre los perfiles del ítem que tienen el dato.

    Se mide en metros de perfil si todos tienen largo; si no, en cantidad de barras.
    Devuelve None si ningún perfil tiene el dato.
    """
    con_dato = [p for p in perfiles if p.hueco is not None and p.cantidad > 0]
    if not con_dato:
        return None
    metros = [_metros(p) for p in con_dato]
    pesos = [p.cantidad for p in con_dato] if None in metros else metros
    total = sum(pesos, Decimal(0))
    hueco = sum((w for w, p in zip(pesos, con_dato, strict=True) if p.hueco), Decimal(0))
    return (hueco / total).quantize(Decimal("0.0001"))
