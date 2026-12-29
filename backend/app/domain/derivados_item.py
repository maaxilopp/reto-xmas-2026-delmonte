from dataclasses import dataclass
from decimal import Decimal
from math import ceil, isfinite

from app.domain.valores import CARACTERISTICAS_POR_TIPO

ENTERO_MAX = 2_147_483_647
SIN_SUBFAMILIA = "sin_subfamilia"  # herraje del catálogo sin subfamilia cargada
MEDIDA_MAX = Decimal("99999999.99")  # NUMERIC(10,2)


class RecursoNoEncontrado(Exception):
    """Recurso inexistente (HTTP 404)."""


class EstadoInvalidoError(Exception):
    """Operación inválida para el estado actual del cálculo (HTTP 409)."""


class ValorInvalidoError(Exception):
    """Dato que no cumple las reglas del dominio (HTTP 422)."""


@dataclass(frozen=True)
class EntradaMaterialDerivado:
    cantidad: Decimal
    familia: str = ""
    unidad: str = ""
    subfamilia: str | None = None
    peso_kg_m: Decimal | None = None
    largo_barra_m: Decimal | None = None


@dataclass(frozen=True)
class ValoresDerivados:
    superficie_m2: Decimal | None
    m2_chapa: Decimal | None
    peso_kg: Decimal | None
    metros_perfil: Decimal | None
    cantidad_barras: int | None
    cant_herrajes: int | None
    herrajes_por_subfamilia: dict[str, int] | None
    uniones: int | None


def _redondear(campo: str, valor: Decimal) -> Decimal:
    if valor > MEDIDA_MAX:
        raise ValorInvalidoError(f"{campo} es demasiado grande: revisar medidas y cantidades")
    return valor.quantize(Decimal("0.01"))


def calcular_superficie_m2(
    *,
    cantidad_item: int,
    ancho_m: Decimal | None,
    alto_m: Decimal | None,
) -> Decimal | None:
    if ancho_m is None or alto_m is None:
        return None
    return _redondear("superficie_m2", ancho_m * alto_m * Decimal(cantidad_item))


def calcular_valores_derivados(
    *,
    cantidad_item: int,
    ancho_m: Decimal | None,
    alto_m: Decimal | None,
    materiales: list[EntradaMaterialDerivado],
) -> ValoresDerivados:
    superficie_m2 = calcular_superficie_m2(
        cantidad_item=cantidad_item,
        ancho_m=ancho_m,
        alto_m=alto_m,
    )

    if not materiales:
        return ValoresDerivados(
            superficie_m2=superficie_m2,
            m2_chapa=None,
            peso_kg=None,
            metros_perfil=None,
            cantidad_barras=None,
            cant_herrajes=None,
            herrajes_por_subfamilia=None,
            uniones=None,
        )

    # Un valor solo se deriva si algún material lo aporta: si no, queda el que se cargó a mano.
    aporto_metros = aporto_barras = aporto_chapa = aporto_herrajes = False
    peso_total = Decimal("0.00")
    aporto_peso = False
    metros_perfil_total = Decimal("0.00")
    barras_total = 0
    m2_chapa_total = Decimal("0.00")
    herrajes_total = 0
    herrajes_por_subfamilia: dict[str, int] = {}

    for mat in materiales:
        familia = (mat.familia or "").strip().lower()
        unidad = (mat.unidad or "").strip().lower()
        cant = mat.cantidad

        es_barra = unidad in {"barra", "barras"}
        es_metro = unidad in {"m", "metro", "metros"}
        # Solo materiales de familia chapa cuentan para m2_chapa
        es_chapa = "chapa" in familia
        es_herraje = "herraje" in familia or familia == "herrajes"
        es_perfil = (
            ("perfil" in familia or "caño" in familia or "tubo" in familia or es_barra or es_metro)
            and not es_chapa
            and not es_herraje
        )

        if es_barra:
            aporto_barras = True
            barras_mat = int(cant.to_integral_value())
            barras_total += barras_mat
            if mat.largo_barra_m is not None:
                metros_mat = cant * mat.largo_barra_m
                if es_perfil:
                    metros_perfil_total += metros_mat
                    aporto_metros = True
                if mat.peso_kg_m is not None:
                    peso_total += metros_mat * mat.peso_kg_m
                    aporto_peso = True
            elif mat.peso_kg_m is not None:
                peso_total += cant * mat.peso_kg_m
                aporto_peso = True
        elif es_metro:
            if es_perfil:
                metros_perfil_total += cant
                aporto_metros = True
            if mat.largo_barra_m is not None and mat.largo_barra_m > 0:
                barras_total += int(ceil(cant / mat.largo_barra_m))
                aporto_barras = True
            if mat.peso_kg_m is not None:
                peso_total += cant * mat.peso_kg_m
                aporto_peso = True
        else:
            if mat.peso_kg_m is not None:
                peso_total += cant * mat.peso_kg_m
                aporto_peso = True

        if es_chapa:
            m2_chapa_total += cant
            aporto_chapa = True

        if es_herraje:
            aporto_herrajes = True
            n_herrajes = int(cant.to_integral_value())
            herrajes_total += n_herrajes
            clave = (mat.subfamilia or "").strip().lower() or SIN_SUBFAMILIA
            herrajes_por_subfamilia[clave] = herrajes_por_subfamilia.get(clave, 0) + n_herrajes

    return ValoresDerivados(
        superficie_m2=superficie_m2,
        m2_chapa=_redondear("m2_chapa", m2_chapa_total) if aporto_chapa else None,
        peso_kg=_redondear("peso_kg", peso_total) if aporto_peso else None,
        metros_perfil=_redondear("metros_perfil", metros_perfil_total) if aporto_metros else None,
        cantidad_barras=barras_total if aporto_barras else None,
        cant_herrajes=herrajes_total if aporto_herrajes else None,
        herrajes_por_subfamilia=herrajes_por_subfamilia if aporto_herrajes else None,
        # ponytail: aproximación (piezas a unir menos una); validar la fórmula con el cliente.
        uniones=max(barras_total + herrajes_total - 1, 0)
        if aporto_barras or aporto_herrajes
        else None,
    )


def validar_caracteristicas(
    tipo_trabajo_codigo: str, caracteristicas: dict[str, object]
) -> dict[str, object]:
    """Valida claves y valores contra `CARACTERISTICAS_POR_TIPO` del tipo de trabajo real."""
    permitidas = CARACTERISTICAS_POR_TIPO.get(tipo_trabajo_codigo, {})
    for clave, valor in caracteristicas.items():
        if clave not in permitidas:
            raise ValorInvalidoError(
                f"'{clave}' no es una característica de '{tipo_trabajo_codigo}'"
            )
        esperado = permitidas[clave]
        if esperado is int:
            if type(valor) is not int or not 0 <= valor <= ENTERO_MAX:
                raise ValorInvalidoError(f"'{clave}' debe ser un entero no negativo")
        elif esperado is Decimal:
            if (
                type(valor) not in (int, float)
                or not isfinite(valor)
                or not 0 <= valor <= MEDIDA_MAX
            ):
                raise ValorInvalidoError(f"'{clave}' debe ser un número no negativo")
        elif esperado is bool:
            if type(valor) is not bool:
                raise ValorInvalidoError(f"'{clave}' debe ser sí/no (true o false)")
        elif not isinstance(valor, str) or valor not in esperado:
            raise ValorInvalidoError(f"Valor inválido para '{clave}': {valor!r}")
    return caracteristicas
