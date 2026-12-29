"""POST /api/v1/factor-analogia: valida el pedido y llama al caso de uso. Sin lógica acá."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from app.application.factor_analogia import BuscarHistorial, PedidoInvalido, calcular_factor
from app.infrastructure.db.lectura_historial import LectorHistorialDb
from app.infrastructure.db.session import BaseNoConfigurada, nueva_sesion

router = APIRouter(tags=["k-NN"])


# ---------------------------------------------------------------- pedido
class Item(BaseModel):
    """Campos de ITEM. Acepta campos extra a propósito: el ITEM todavía puede cambiar."""

    model_config = ConfigDict(extra="allow")
    id: int | str | None = None
    tipo_trabajo: str
    caracteristicas: dict[str, Any] = Field(default_factory=dict)


class HorasTarea(BaseModel):
    horas_reales: float
    horas_reglas: float


class EntradaHistorial(BaseModel):
    model_config = ConfigDict(extra="allow")
    item: Item
    horas_reales: float
    horas_reglas: float = Field(
        description="Calculadas con la versión de reglas VIGENTE (estimación retroactiva)"
    )
    registro_completo: bool = True
    es_medido: bool = True
    por_tarea: dict[str, HorasTarea] = Field(
        default_factory=dict,
        description="Horas por tarea, si el registro las separa. Ej.: {'pintura': {...}}",
    )


class Pedido(BaseModel):
    item: Item
    historial: list[EntradaHistorial] | None = Field(
        default=None,
        description="Sin `historial` (o en null), se lee de la base: ítems de obras terminadas "
        "del mismo tipo de trabajo, como los arma el backend. Una lista, aunque esté vacía, "
        "se usa tal cual.",
    )


# ---------------------------------------------------------------- respuesta
class Referencia(BaseModel):
    item_historico_id: int | str | None
    posicion: int
    similitud: float
    ratio: float


class FactorTarea(BaseModel):
    factor_analogia: float
    factor_min: float
    factor_max: float
    confianza: Literal["baja", "media", "alta"]
    comparables: int
    referencias: list[Referencia]


class Respuesta(BaseModel):
    usa_knn: bool
    factor_analogia: float
    factor_min: float | None = Field(
        description="horas_min = horas_reglas × factor_min (null sin k-NN)"
    )
    factor_max: float | None = Field(
        description="horas_max = horas_reglas × factor_max (null sin k-NN)"
    )
    confianza: Literal["baja", "media", "alta"]
    comparables: int
    referencias: list[Referencia]
    factores_por_tarea: dict[str, FactorTarea] = Field(
        description="Factor propio de las tareas con datos suficientes. "
        "Las tareas que no aparecen usan factor_analogia."
    )
    motivo: str
    version_modelo: str


def buscar_historial_db() -> BuscarHistorial:
    """Lee el historial de la base. La sesión se abre solo si el pedido no trae historial."""

    def buscar(item):
        with nueva_sesion() as db:
            return LectorHistorialDb(db).historial(item)

    return buscar


@router.post("/factor-analogia", response_model=Respuesta)
def factor_analogia(
    pedido: Pedido, buscar: Annotated[BuscarHistorial, Depends(buscar_historial_db)]
) -> dict[str, Any]:
    historial = None if pedido.historial is None else [e.model_dump() for e in pedido.historial]
    try:
        return calcular_factor(pedido.item.model_dump(), historial, buscar)
    except PedidoInvalido as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except (BaseNoConfigurada, SQLAlchemyError):
        raise HTTPException(
            status_code=503, detail="No se pudo leer el historial de la base"
        ) from None
