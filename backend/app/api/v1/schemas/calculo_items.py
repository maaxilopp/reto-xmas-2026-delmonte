from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain import valores as valores_mod
from app.domain.derivados_item import ENTERO_MAX


def _lista_permitida(nombre_atributo: str) -> set[str] | None:
    raw = getattr(valores_mod, nombre_atributo, None)
    if raw is None:
        return None
    if isinstance(raw, dict):
        return {str(k) for k in raw.keys()}
    return {str(v) for v in raw}


def _validar_valor_en_lista(valor: str | None, nombre_atributo: str, campo: str) -> str | None:
    if valor is None:
        return None
    permitidos = _lista_permitida(nombre_atributo)
    if permitidos is not None and valor not in permitidos:
        raise ValueError(f"Valor inválido para {campo}: '{valor}'")
    return valor


Id = Annotated[int, Field(gt=0, le=ENTERO_MAX)]
Entero = Annotated[int, Field(ge=0, le=ENTERO_MAX)]
Medida = Annotated[
    Decimal, Field(ge=Decimal("0"), le=Decimal("99999999.99"), allow_inf_nan=False)
]  # NUMERIC(10,2)


class ItemCalculoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo_trabajo_id: Id
    nombre: str = Field(..., min_length=1, max_length=120)
    cantidad: int = Field(default=1, ge=1, le=ENTERO_MAX)
    complejidad: str = "intermedio"
    ancho_m: Medida | None = None
    alto_m: Medida | None = None
    proceso_soldadura: str | None = None
    tipo_cordon: str | None = None
    terminacion: str | None = None
    tercerizado: list[str] = Field(default_factory=list)
    caracteristicas: dict[str, Any] = Field(default_factory=dict)
    lleva_colocacion: bool = False
    altura_colocacion_m: Medida | None = None
    peso_kg: Medida | None = None
    metros_perfil: Medida | None = None
    cantidad_barras: Entero | None = None
    m2_chapa: Medida | None = None
    superficie_m2: Medida | None = None
    n_cortes: Entero | None = None
    perforaciones: Entero | None = None
    uniones: Entero | None = None
    metros_soldadura: Medida | None = None
    cant_herrajes: Entero | None = None
    anclajes: Entero | None = None
    registro_completo: bool = False

    @field_validator("nombre")
    @classmethod
    def _nombre_seguro(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("nombre no puede tener caracteres nulos")
        return v

    @model_validator(mode="after")
    def _validar_listas(self) -> "ItemCalculoIn":
        _validar_valor_en_lista(self.complejidad, "COMPLEJIDAD", "complejidad")
        _validar_valor_en_lista(self.proceso_soldadura, "PROCESO_SOLDADURA", "proceso_soldadura")
        _validar_valor_en_lista(self.tipo_cordon, "TIPO_CORDON", "tipo_cordon")
        _validar_valor_en_lista(self.terminacion, "TERMINACION", "terminacion")
        for item in self.tercerizado:
            _validar_valor_en_lista(item, "TERCERIZADO", "tercerizado")
        # Las claves y valores de `caracteristicas` dependen del tipo de trabajo (se mira en BD).
        return self


class ItemMaterialIn(BaseModel):
    material_id: Id
    cantidad: Decimal = Field(
        ..., ge=Decimal("0.01"), le=Decimal("99999999.99"), allow_inf_nan=False
    )


class ItemMedidasIn(BaseModel):
    ancho_m: Medida | None = None
    alto_m: Medida | None = None


class ItemCalculoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    calculo_id: int
    nro_item: int
    tipo_trabajo_id: int
    nombre: str
    cantidad: int
    complejidad: str
    ancho_m: Decimal | None = None
    alto_m: Decimal | None = None
    proceso_soldadura: str | None = None
    tipo_cordon: str | None = None
    terminacion: str | None = None
    tercerizado: list[str] = Field(default_factory=list)
    caracteristicas: dict[str, Any] = Field(default_factory=dict)
    lleva_colocacion: bool = False
    altura_colocacion_m: Decimal | None = None
    peso_kg: Decimal | None = None
    metros_perfil: Decimal | None = None
    cantidad_barras: int | None = None
    m2_chapa: Decimal | None = None
    superficie_m2: Decimal | None = None
    n_cortes: int | None = None
    perforaciones: int | None = None
    uniones: int | None = None
    metros_soldadura: Decimal | None = None
    cant_herrajes: int | None = None
    herrajes_por_subfamilia: dict[str, int] = Field(default_factory=dict)
    anclajes: int | None = None
    registro_completo: bool = False
