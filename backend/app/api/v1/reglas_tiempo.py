from re import fullmatch
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain.valores import CAMPOS_CONTABLES, CONDICION_REGEX
from app.infrastructure.db.models import ReglaTiempo, Tarea
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["reglas-tiempo"])
Db = Annotated[Session, Depends(get_db)]
# Topes de las columnas: NUMERIC(10,2), INTEGER y VARCHAR(30). Sin ellos la base da un 500.
Minutos = Annotated[float, Field(ge=0, lt=99_999_999, allow_inf_nan=False)]
Id = Annotated[int, Field(gt=0, le=2_147_483_647)]
EstadoMedicion = Annotated[str, Field(min_length=1, max_length=30, pattern=r"^[^\x00]+$")]


def _validar_campo(valor: str) -> str:
    valor = valor.strip()
    if valor not in CAMPOS_CONTABLES:
        opciones = ", ".join(CAMPOS_CONTABLES)
        raise ValueError(f"se_cuenta_por '{valor}' no se puede calcular. Opciones: {opciones}")
    return valor


def _validar_condicion(valor: str | None) -> str | None:
    """La condición vacía es válida: significa que la regla se aplica siempre."""
    if not valor:
        return valor
    texto = valor.strip()
    if not texto:
        return ""
    if not fullmatch(CONDICION_REGEX, texto):
        raise ValueError(
            "la condición tiene que tener el formato campo=valor; campo2=valor1|valor2 "
            "(por ejemplo proceso_soldadura=mig)"
        )
    return texto


class ReglaTiempoIn(BaseModel):
    tarea_id: Id
    se_cuenta_por: str
    condicion: str | None = None
    preparacion_min: Minutos = 0
    min_oficial: Minutos = 0
    min_medio_oficial: Minutos = 0
    min_peon: Minutos = 0
    activa: bool = True
    estado_medicion: EstadoMedicion = "a validar"

    @field_validator("se_cuenta_por")
    @classmethod
    def validar_campo(cls, valor: str) -> str:
        return _validar_campo(valor)

    @field_validator("condicion")
    @classmethod
    def validar_condicion(cls, valor: str | None) -> str | None:
        return _validar_condicion(valor)


class ReglaTiempoPatch(BaseModel):
    tarea_id: Id | None = None
    se_cuenta_por: str | None = None
    condicion: str | None = None
    preparacion_min: Minutos | None = None
    min_oficial: Minutos | None = None
    min_medio_oficial: Minutos | None = None
    min_peon: Minutos | None = None
    activa: bool | None = None
    estado_medicion: EstadoMedicion | None = None

    @field_validator("se_cuenta_por")
    @classmethod
    def validar_campo(cls, valor: str | None) -> str | None:
        return None if valor is None else _validar_campo(valor)

    @field_validator("condicion")
    @classmethod
    def validar_condicion(cls, valor: str | None) -> str | None:
        return _validar_condicion(valor)


class ReglaTiempoOut(BaseModel):
    id: int
    tarea_id: int
    tarea_nombre: str
    se_cuenta_por: str
    condicion: str | None
    preparacion_min: float
    min_oficial: float
    min_medio_oficial: float
    min_peon: float
    activa: bool
    estado_medicion: str


def _validar_tarea(db: Session, tarea_id: int) -> Tarea:
    tarea = db.get(Tarea, tarea_id)
    if tarea is None:
        raise HTTPException(status_code=422, detail=f"La tarea '{tarea_id}' no existe")
    return tarea


def _respuesta(regla: ReglaTiempo) -> ReglaTiempoOut:
    return ReglaTiempoOut(
        id=regla.id,
        tarea_id=regla.tarea_id,
        tarea_nombre=regla.tarea.nombre,
        se_cuenta_por=regla.se_cuenta_por,
        condicion=regla.condicion,
        preparacion_min=float(regla.preparacion_min),
        min_oficial=float(regla.min_oficial),
        min_medio_oficial=float(regla.min_medio_oficial),
        min_peon=float(regla.min_peon),
        activa=regla.activa,
        estado_medicion=regla.estado_medicion,
    )


@router.get("/reglas-tiempo", response_model=list[ReglaTiempoOut])
def listar_reglas(db: Db) -> list[ReglaTiempoOut]:
    reglas = db.scalars(
        select(ReglaTiempo).options(joinedload(ReglaTiempo.tarea)).order_by(ReglaTiempo.id)
    )
    return [_respuesta(regla) for regla in reglas]


@router.post("/reglas-tiempo", response_model=ReglaTiempoOut, status_code=status.HTTP_201_CREATED)
def crear_regla(body: ReglaTiempoIn, db: Db) -> ReglaTiempoOut:
    _validar_tarea(db, body.tarea_id)
    regla = ReglaTiempo(
        tarea_id=body.tarea_id,
        se_cuenta_por=body.se_cuenta_por,
        condicion=body.condicion or None,
        preparacion_min=body.preparacion_min,
        min_oficial=body.min_oficial,
        min_medio_oficial=body.min_medio_oficial,
        min_peon=body.min_peon,
        activa=body.activa,
        estado_medicion=body.estado_medicion,
    )
    db.add(regla)
    db.commit()
    db.refresh(regla)
    return _respuesta(regla)


@router.patch("/reglas-tiempo/{regla_id}", response_model=ReglaTiempoOut)
def modificar_regla(
    regla_id: Annotated[int, Path(gt=0, le=2_147_483_647)], body: ReglaTiempoPatch, db: Db
) -> ReglaTiempoOut:
    regla = db.scalar(
        select(ReglaTiempo).options(joinedload(ReglaTiempo.tarea)).where(ReglaTiempo.id == regla_id)
    )
    if regla is None:
        raise HTTPException(status_code=404, detail="Regla no encontrada")
    cambios = body.model_dump(exclude_unset=True)
    if "condicion" in cambios and cambios["condicion"] is None:
        cambios["condicion"] = ""  # null también significa "se aplica siempre"
    if any(valor is None for valor in cambios.values()):
        raise HTTPException(status_code=422, detail="Los campos informados no pueden ser null")
    if "tarea_id" in cambios:
        tarea = _validar_tarea(db, cambios.pop("tarea_id"))
        regla.tarea = tarea
    if "condicion" in cambios:
        regla.condicion = cambios.pop("condicion") or None
    for campo, valor in cambios.items():
        setattr(regla, campo, valor)
    db.commit()
    db.refresh(regla)
    return _respuesta(regla)
