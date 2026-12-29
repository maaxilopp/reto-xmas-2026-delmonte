from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException

from app.application.errores import Conflicto, DatosInvalidos, NoEncontrado


@contextmanager
def errores_http() -> Iterator[None]:
    """Traduce los errores de los casos de uso a respuestas HTTP."""
    try:
        yield
    except NoEncontrado as e:
        raise HTTPException(404, str(e)) from e
    except Conflicto as e:
        raise HTTPException(409, str(e)) from e
    except DatosInvalidos as e:
        raise HTTPException(422, str(e)) from e
