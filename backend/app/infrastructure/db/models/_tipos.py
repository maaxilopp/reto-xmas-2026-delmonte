"""Tipos y helpers comunes de los modelos."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from sqlalchemy import CheckConstraint, DateTime, Numeric, func
from sqlalchemy.orm import mapped_column

# Horas, minutos, kilos, metros: NUMERIC(10,2) para que las cuentas den igual en todos lados.
Cantidad = Annotated[Decimal, mapped_column(Numeric(10, 2))]
CreadoEn = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]


def _lista(permitidos: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in permitidos)


def valores(columna: str, *permitidos: str) -> CheckConstraint:
    """CHECK de valores permitidos (más fácil de cambiar en una migración que un ENUM)."""
    return CheckConstraint(f"{columna} IN ({_lista(permitidos)})", name=f"{columna}_valido")


def valores_opcional(columna: str, permitidos: tuple[str, ...]) -> CheckConstraint:
    """Como `valores`, pero la columna puede ser NULL."""
    return CheckConstraint(
        f"{columna} IS NULL OR {columna} IN ({_lista(permitidos)})", name=f"{columna}_valido"
    )


def lista_de_valores(columna: str, permitidos: tuple[str, ...]) -> CheckConstraint:
    """CHECK para una columna ARRAY: todos sus elementos tienen que estar en la lista."""
    return CheckConstraint(
        f"{columna} <@ ARRAY[{_lista(permitidos)}]::varchar[]", name=f"{columna}_valido"
    )
