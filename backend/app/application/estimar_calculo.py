"""Caso de uso de #14: estimar un cálculo con el módulo de cálculo (Core) y guardar el resultado.

El backend NO calcula horas: manda todos los ítems al Core en UNA llamada y guarda lo que
devuelve, una fila por tarea y rol. El traslado (tarea por cálculo) el Core lo calcula una sola
vez en `calculo`; acá se guarda repartido entre los ítems con colocación según `traslado_asignado`,
así los totales no lo cuentan dos veces. No sabe nada de FastAPI ni de la base: recibe todo por
parámetro, así se prueba con objetos falsos.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from typing import Literal

import httpx

from app.application.errores import Conflicto, NoEncontrado
from app.domain.proporcion_hueco import PerfilParaHueco, calcular_proporcion_hueco
from app.domain.resumen_estimacion import DetalleResumenEntrada, calcular_resumen_estimacion

logger = logging.getLogger(__name__)
_DOS_DECIMALES = Decimal("0.01")
TipoEstimacion = Literal["original", "retroactiva"]

# Datos del ítem que se mandan tal cual al Core (mismos nombres). Los que están vacíos no van.
CAMPOS_DEL_ITEM = (
    "cantidad",
    "ancho_m",
    "alto_m",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "uniones",
    "metros_soldadura",
    "cant_herrajes",
    "anclajes",
    "complejidad",
    "proceso_soldadura",
    "tipo_cordon",
    "terminacion",
    "tercerizado",
    "lleva_colocacion",
    "altura_colocacion_m",
    "caracteristicas",
)


class CalculoNoExiste(NoEncontrado):
    """El cálculo pedido no está en la base. La API lo convierte en 404."""


class CalculoSinItems(Conflicto):
    """No se puede estimar un cálculo sin ítems. La API lo convierte en 409."""


class ConfiguracionIncompleta(Conflicto):
    """El Core devolvió algo que no está en el catálogo (una regla o un rol). La API: 409."""


class ModuloCalculoCaido(Exception):
    """El Core no respondió o dio error. La API lo convierte en 502."""


class RespuestaCoreInvalida(ModuloCalculoCaido):
    """El Core respondió, pero la respuesta no se puede usar para estimar."""


class RetroactivaSinDetalle(Conflicto):
    """Las reglas no produjeron horas utilizables para el historial."""


@dataclass(frozen=True)
class DetalleCalculado:
    """Horas de un ítem, una tarea y un rol."""

    tarea_id: int
    rol_id: int
    horas_reglas: Decimal
    horas_sugeridas: Decimal  # horas del rol con el margen (el margen va sobre las horas)
    horas_min: Decimal | None = None
    horas_max: Decimal | None = None
    regla_id: int | None = None  # la regla del Core que produjo estas horas
    explicacion: dict | None = None  # T, Q, C, F y condición con los que el Core hizo la cuenta
    factor_analogia: Decimal | None = None  # el de la IA, si se usó k-NN (#16)
    metodo: str = "reglas"  # "reglas" o "reglas_knn"


def _numero(valor):
    return float(valor) if isinstance(valor, Decimal) else valor


def datos_del_item(item, tipo_trabajo: str) -> dict:
    """Los datos que se mandan al Core para un ítem: solo los que el ítem tiene."""
    datos = {"id": item.id, "tipo_trabajo": tipo_trabajo}
    for campo in CAMPOS_DEL_ITEM:
        valor = getattr(item, campo, None)
        if valor is not None and valor != [] and valor != {}:
            datos[campo] = _numero(valor)
    # `peso_kg` ya va en CAMPOS_DEL_ITEM: el ítem lo guarda (derivado de los materiales o a mano).
    # Sin perfiles con dato de hueco se asume macizo (0): es el tiempo de corte de siempre.
    # Así un ítem sin materiales cargados se sigue estimando en vez de quedar sin corte.
    proporcion = calcular_proporcion_hueco(_perfiles_del_item(item))
    datos["proporcion_hueco"] = float(proporcion) if proporcion is not None else 0.0
    return datos


def _perfiles_del_item(item) -> list[PerfilParaHueco]:
    perfiles = []
    for asoc in getattr(item, "materiales", None) or []:
        material = getattr(asoc, "material", None)
        if material is not None:
            perfiles.append(
                PerfilParaHueco(
                    asoc.cantidad, material.unidad, material.hueco, material.largo_barra_m
                )
            )
    return perfiles


def payload_del_calculo(items, tipos: dict[int, str], distancia_km) -> dict:
    """El pedido al Core: todos los ítems del cálculo. Sin margen: lo suma el backend."""
    payload = {"items": [datos_del_item(i, tipos.get(i.tipo_trabajo_id, "")) for i in items]}
    if distancia_km is not None:
        payload["distancia_km"] = float(distancia_km)
    return payload


def _dos(valor) -> Decimal:
    return Decimal(str(valor)).quantize(_DOS_DECIMALES)


CLAVES_EXPLICACION = (
    "tiempo_preparacion_min",
    "cantidad",
    "minutos_por_unidad",
    "minutos_por_rol",
    "rol_preparacion",
    "factor_complejidad",
    "condicion",
    "condiciones",
    "explicacion",
)


def _explicacion(tarea: dict, parte: Decimal | None) -> dict:
    datos = {c: tarea[c] for c in CLAVES_EXPLICACION if c in tarea}
    if parte is not None:  # traslado: la cuenta es de toda la obra, al ítem le toca esta parte
        datos["parte_del_calculo"] = float(parte)
    return datos


def detalles_de_tareas(
    tareas: list[dict],
    tarea_por_regla: dict[int, int],
    rol_por_clave: dict[str, int],
    margen_pct: Decimal,
    parte: Decimal | None = None,
) -> list[DetalleCalculado]:
    """Una fila por tarea y rol con horas > 0, a partir del `detalle` del Core.

    `parte` (0 a 1): fracción de las tareas que le toca al ítem (traslado repartido).
    """
    factor = parte if parte is not None else Decimal(1)
    filas: dict[tuple[int, int], DetalleCalculado] = {}
    for tarea in tareas:
        tarea_id = tarea_por_regla.get(tarea.get("regla_id"))
        horas_min = Decimal(str(tarea["horas_min"]))
        horas_max = Decimal(str(tarea["horas_max"]))
        if not horas_min.is_finite() or not horas_max.is_finite():
            raise ValueError("El rango de horas debe ser finito")
        horas_tarea = sum(tarea["horas_por_rol"].values())
        for clave, horas in tarea["horas_por_rol"].items():
            if horas <= 0:
                continue
            if tarea_id is None or clave not in rol_por_clave:
                raise ConfiguracionIncompleta(
                    f"El Core devolvió la regla {tarea.get('regla_id')} / rol '{clave}', "
                    "que no están en el catálogo"
                )
            # ponytail: el Core da el rango por tarea, no por rol; se reparte proporcional a
            # las horas del rol. Si el Core lo devuelve por rol, usar ese valor.
            proporcion = Decimal(str(horas)) / Decimal(str(horas_tarea))
            horas_rol = Decimal(str(horas)) * factor
            nuevo = DetalleCalculado(
                tarea_id,
                rol_por_clave[clave],
                _dos(horas_rol),
                _dos(horas_rol * (1 + margen_pct / 100)),
                _dos(horas_min * proporcion * factor),
                _dos(horas_max * proporcion * factor),
                tarea["regla_id"],
                _explicacion(tarea, parte),
            )
            previo = filas.get((tarea_id, nuevo.rol_id))
            if previo:  # dos reglas de la misma tarea: la base guarda una sola fila por rol
                nuevo = DetalleCalculado(
                    tarea_id,
                    nuevo.rol_id,
                    previo.horas_reglas + nuevo.horas_reglas,
                    previo.horas_sugeridas + nuevo.horas_sugeridas,
                    previo.horas_min + nuevo.horas_min,
                    previo.horas_max + nuevo.horas_max,
                    previo.regla_id,  # ponytail: una sola regla por fila; si hay dos, la primera
                    previo.explicacion,
                )
            filas[(tarea_id, nuevo.rol_id)] = nuevo
    return list(filas.values())


def _partes_del_traslado(respuesta: dict) -> dict[object, Decimal]:
    """Qué fracción del traslado (`calculo.detalle`) le toca a cada ítem.

    ponytail: la fracción sale de `traslado_asignado.horas` sobre las horas del traslado; es
    exacta con una regla de traslado o con reparto parejo, y en todos los casos las partes suman
    1, así el traslado no se cuenta dos veces. Si hubiera varias reglas con reparto distinto,
    pedirle al Core el reparto por regla.
    """
    total = sum(Decimal(str(t["horas"])) for t in respuesta["calculo"].get("detalle", []))
    if total <= 0:
        return {}
    asignadas = {
        i["id"]: Decimal(str(i["traslado_asignado"]["horas"]))
        for i in respuesta["items"]
        if i.get("traslado_asignado")
    }
    return {id_item: horas / total for id_item, horas in asignadas.items() if horas > 0}


def detalles_de_la_respuesta(
    respuesta: dict,
    tarea_por_regla: dict[int, int],
    rol_por_clave: dict[str, int],
    margen_pct: Decimal,
) -> list[tuple[int, DetalleCalculado]]:
    """(id del ítem, detalle) de toda la respuesta: tareas propias + traslado repartido."""
    detalles: list[tuple[int, DetalleCalculado]] = []
    for item in respuesta["items"]:
        detalles.extend(
            (item["id"], d)
            for d in detalles_de_tareas(
                item.get("detalle", []), tarea_por_regla, rol_por_clave, margen_pct
            )
        )
    tareas_calculo = respuesta["calculo"].get("detalle", [])
    partes = _partes_del_traslado(respuesta)
    if tareas_calculo and not partes:
        raise ConfiguracionIncompleta("El Core calculó el traslado pero no lo asignó a ningún ítem")
    for id_item, parte in partes.items():
        detalles.extend(
            (id_item, d)
            for d in detalles_de_tareas(
                tareas_calculo, tarea_por_regla, rol_por_clave, margen_pct, parte
            )
        )
    return detalles


def avisos_de_la_respuesta(respuesta: dict, nro_por_id: dict) -> list[str]:
    """Lo que el Core no pudo calcular (`sin_calcular`) y los ítems parciales.

    Las reglas que no aplican (`no_aplica`) no son aviso.
    """

    def _linea(donde: str, o: dict) -> str:
        return f"{donde}: {o.get('tarea') or o.get('regla_id')}: {o.get('motivo')}"

    avisos = []
    for item in respuesta["items"]:
        donde = f"Ítem {nro_por_id.get(item['id'], item['id'])}"
        avisos.extend(_linea(donde, o) for o in item.get("sin_calcular", []))
        if item.get("parcial"):
            avisos.append(f"{donde}: horas por reglas incompletas (faltan datos)")
    avisos.extend(_linea("Traslado", o) for o in respuesta["calculo"].get("sin_calcular", []))
    return avisos


def estimar_calculo(
    calculo_id,
    calculos,
    estimaciones,
    core: Callable[[dict], dict],
    catalogo,
    margen_pct: Decimal,
    *,
    tipo: TipoEstimacion = "original",
    knn=None,
):
    """Crea una estimación nueva por reglas. Si el Core falla, no guarda nada.

    `core(payload)` es la llamada al Core; `catalogo` da `codigos_de_tipo_trabajo()`,
    `tarea_por_regla()`, `roles_por_clave()` y `version_reglas()`.
    `knn(calculo, detalles, margen_pct, tipos)` (#16) ajusta las horas con el módulo de IA y
    devuelve un `ResultadoKnn`; solo se usa en las originales.
    """
    calculo = calculos.obtener(calculo_id)
    if calculo is None:
        raise CalculoNoExiste("El cálculo no existe")
    if not calculo.items:
        raise CalculoSinItems("El cálculo no tiene ítems")

    tipos = catalogo.codigos_de_tipo_trabajo()
    tarea_por_regla = catalogo.tarea_por_regla()
    rol_por_clave = catalogo.roles_por_clave()

    # Se pide TODO en una llamada y recién después se guarda: si el Core falla todavía no se
    # escribió nada, no queda una estimación incompleta.
    payload = payload_del_calculo(calculo.items, tipos, calculo.distancia_km)
    try:
        respuesta = core(payload)
    except httpx.HTTPError as e:
        raise ModuloCalculoCaido from e
    except ValueError as e:
        logger.warning("Respuesta inválida del Core para cálculo %s: JSON ilegible", calculo_id)
        raise RespuestaCoreInvalida from e

    nro_por_id = {i.id: i.nro_item for i in calculo.items}
    try:
        if not isinstance(respuesta["items"], list):
            raise TypeError("items debe ser una lista")
        detalles = detalles_de_la_respuesta(respuesta, tarea_por_regla, rol_por_clave, margen_pct)
        avisos = avisos_de_la_respuesta(respuesta, nro_por_id)
    except KeyError as e:
        logger.warning(
            "Respuesta inválida del Core para cálculo %s: falta %s", calculo_id, e.args[0]
        )
        raise RespuestaCoreInvalida from e
    except (AttributeError, TypeError, ValueError, DecimalException) as e:
        logger.warning(
            "Respuesta inválida del Core para cálculo %s: %s", calculo_id, type(e).__name__
        )
        raise RespuestaCoreInvalida from e

    if tipo == "retroactiva" and not any(d.horas_reglas > 0 for _, d in detalles):
        raise RetroactivaSinDetalle("Las reglas no devolvieron horas para la obra histórica")

    resultado_knn = None
    confianza_ia = {}
    if knn is not None and tipo == "original":
        resultado_knn = knn(calculo, detalles, margen_pct, tipos)
        detalles = resultado_knn.detalles
        avisos.extend(resultado_knn.avisos)
        confianza_ia = resultado_knn.confianza_por_item

    # Rango y confianza: la misma cuenta del resumen (sin k-NN, la confianza es por parámetros).
    clave_por_rol = {rol_id: clave for clave, rol_id in rol_por_clave.items()}
    resumen = calcular_resumen_estimacion(
        [
            DetalleResumenEntrada(
                clave_por_rol[d.rol_id],
                d.horas_sugeridas,
                d.horas_min,
                d.horas_max,
                uso_knn=d.metodo == "reglas_knn",
                confianza_ia=confianza_ia.get(item_id),
            )
            for item_id, d in detalles
        ]
    )

    return estimaciones.crear(
        calculo_id=calculo.id,
        tipo=tipo,
        margen_pct=margen_pct,
        version_reglas=catalogo.version_reglas(),
        detalles=detalles,
        total_horas=sum((d.horas_sugeridas for _, d in detalles), Decimal(0)),
        horas_min=resumen.horas_min,
        horas_max=resumen.horas_max,
        confianza=resumen.confianza,
        aviso="\n".join(avisos) or None,
        metodo="reglas_knn" if resultado_knn and resultado_knn.confianza_por_item else "reglas",
        version_modelo=resultado_knn.version_modelo if resultado_knn else None,
        referencias=resultado_knn.referencias if resultado_knn else [],
    )
