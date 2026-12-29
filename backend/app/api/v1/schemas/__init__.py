"""Schemas Pydantic de la API (`XxxIn` / `XxxOut`), un archivo por recurso."""

from typing import Annotated

from fastapi import Path
from pydantic import StringConstraints

# Topes de las columnas de la base: sin ellos un texto largo, un NUL o un id enorme dan 500.
IdPath = Annotated[int, Path(gt=0, le=2_147_483_647)]


def texto(max_length: int):
    return Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=max_length, pattern=r"^[^\x00]+$"
        ),
    ]
