from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.v1 import router as api_v1
from app.core.config import settings
from app.domain.reglas import DatoInvalido
from app.infrastructure.db.lectura_reglas import ParametroInvalido

app = FastAPI(title=settings.app_name)
app.include_router(api_v1)


@app.exception_handler(RequestValidationError)
async def _error_de_validacion(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Sin `input` ni `ctx`: un Infinity/NaN en el cuerpo haría fallar la serialización (500).
    errores = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errores})


@app.exception_handler(ParametroInvalido)
async def _error_de_parametro(_: Request, exc: ParametroInvalido) -> JSONResponse:
    # Un parámetro de la base mal cargado no puede calcularse en silencio: se avisa cuál es.
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(DatoInvalido)
async def _error_de_dato(_: Request, exc: DatoInvalido) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})
