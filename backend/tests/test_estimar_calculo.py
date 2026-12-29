from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.application.estimar_calculo import (
    CalculoNoExiste,
    CalculoSinItems,
    ConfiguracionIncompleta,
    ModuloCalculoCaido,
    RetroactivaSinDetalle,
    estimar_calculo,
)

MARGEN = Decimal("10")


class CalculosFalsos:
    def __init__(self, calculo):
        self.calculo = calculo

    def obtener(self, calculo_id):
        return self.calculo


class EstimacionesFalsas:
    def __init__(self):
        self.guardadas = []

    def crear(self, **datos):
        self.guardadas.append(datos)
        return datos


class CatalogoFalso:
    def codigos_de_tipo_trabajo(self):
        return {1: "porton"}

    def tarea_por_regla(self):
        return {5: 50, 6: 60}

    def roles_por_clave(self):
        return {"oficial": 1, "medio_oficial": 2, "peon": 3}

    def version_reglas(self):
        return "reglas-v1"


EXPLICACION = {
    "tiempo_preparacion_min": 30.0,
    "cantidad": 8.0,
    "minutos_por_unidad": 5.0,
    "minutos_por_rol": {"oficial": 5.0},
    "rol_preparacion": "oficial",
    "factor_complejidad": 1.0,
    "condicion": None,
    "condiciones": [],
}
# Una tarea de soldadura: 10 h de oficial y 4 de peón, rango 12 a 21 h para la tarea.
SOLDADURA = {
    "regla_id": 5,
    "tarea": "Soldadura",
    "horas": 14,
    "horas_por_rol": {"oficial": 10, "medio_oficial": 0, "peon": 4},
    "horas_min": 12,
    "horas_max": 21,
    **EXPLICACION,
}
# Traslado: 6 h de oficial en toda la obra, una sola vez, en `calculo`.
TRASLADO = {
    "regla_id": 6,
    "tarea": "Traslado",
    "horas": 6,
    "horas_por_rol": {"oficial": 6},
    "horas_min": 6,
    "horas_max": 6,
}


def respuesta_core(ids, *, traslado_a=(), sin_calcular=None, parcial=False, calculo_sin=()):
    """La respuesta nueva del Core: `items[]`, `calculo` y totales (sin margen)."""
    reparto = {i: {"horas": 6 / len(traslado_a)} for i in traslado_a}
    return {
        "items": [
            {
                "id": i,
                "parcial": parcial,
                "detalle": [SOLDADURA],
                "sin_calcular": sin_calcular or [],
                "no_aplica": [{"regla_id": 9, "tipo": "condicion_no_cumple", "motivo": "x"}],
                "traslado_asignado": reparto.get(i),
            }
            for i in ids
        ],
        "calculo": {
            "detalle": [TRASLADO] if traslado_a else [],
            "sin_calcular": list(calculo_sin),
        },
    }


RESPUESTA = respuesta_core([1, 2])


def _calculo(cantidad_items):
    items = [
        SimpleNamespace(
            id=i, nro_item=i, tipo_trabajo_id=1, cantidad=2, uniones=Decimal("8"), ancho_m=None,
            tercerizado=[], caracteristicas={}, complejidad="intermedio",
        )
        for i in range(1, cantidad_items + 1)
    ]  # fmt: skip
    return SimpleNamespace(id=1, items=items, distancia_km=Decimal("12.5"))


def _estimar(calculo, estimaciones, core):
    return estimar_calculo(1, CalculosFalsos(calculo), estimaciones, core, CatalogoFalso(), MARGEN)


def test_una_sola_llamada_con_todos_los_items_y_una_fila_por_rol():
    pedidos = []

    def core(payload):
        pedidos.append(payload)
        return RESPUESTA

    estimaciones = EstimacionesFalsas()
    _estimar(_calculo(2), estimaciones, core)

    assert pedidos == [
        {
            "items": [
                {
                    "id": i,
                    "tipo_trabajo": "porton",
                    "cantidad": 2,
                    "uniones": 8.0,
                    "complejidad": "intermedio",
                    "proporcion_hueco": 0.0,
                }
                for i in (1, 2)
            ],
            "distancia_km": 12.5,
        }
    ]  # sin margen: lo suma el backend
    guardada = estimaciones.guardadas[0]
    assert guardada["tipo"] == "original"
    assert guardada["version_reglas"] == "reglas-v1"
    assert guardada["aviso"] is None
    por_item = [d for i, d in guardada["detalles"] if i == 1]
    assert [(d.rol_id, d.horas_reglas, d.horas_sugeridas) for d in por_item] == [
        (1, Decimal("10.00"), Decimal("11.00")),
        (3, Decimal("4.00"), Decimal("4.40")),
    ]
    assert [d.regla_id for d in por_item] == [5, 5]
    assert por_item[0].explicacion["tiempo_preparacion_min"] == 30.0
    assert "parte_del_calculo" not in por_item[0].explicacion
    # el rango de la tarea (12 a 21) se reparte según las horas de cada rol
    assert [(d.horas_min, d.horas_max) for d in por_item] == [
        (Decimal("8.57"), Decimal("15.00")),
        (Decimal("3.43"), Decimal("6.00")),
    ]
    assert guardada["total_horas"] == Decimal("30.80")  # 2 x (11 + 4.4)
    assert (guardada["horas_min"], guardada["horas_max"]) == (Decimal("24.00"), Decimal("42.00"))
    assert guardada["confianza"] == "por_parametros"


def test_obra_de_tres_items_cuenta_el_traslado_una_vez():
    estimaciones = EstimacionesFalsas()
    _estimar(_calculo(3), estimaciones, lambda p: respuesta_core([1, 2, 3], traslado_a=[1, 2, 3]))

    guardada = estimaciones.guardadas[0]
    traslados = [(i, d) for i, d in guardada["detalles"] if d.tarea_id == 60]
    assert [(i, d.horas_reglas, d.horas_sugeridas) for i, d in traslados] == [
        (i, Decimal("2.00"), Decimal("2.20")) for i in (1, 2, 3)
    ]
    assert sum(d.horas_reglas for _, d in traslados) == Decimal("6.00")  # = calculo.detalle
    assert traslados[0][1].regla_id == 6
    assert traslados[0][1].explicacion["parte_del_calculo"] == pytest.approx(1 / 3)
    # 3 x (11 + 4.4) de soldadura + 6 h de traslado con margen (6,60)
    assert guardada["total_horas"] == Decimal("52.80")


def test_traslado_solo_a_los_items_con_colocacion():
    estimaciones = EstimacionesFalsas()
    _estimar(_calculo(3), estimaciones, lambda p: respuesta_core([1, 2, 3], traslado_a=[2, 3]))
    traslados = [i for i, d in estimaciones.guardadas[0]["detalles"] if d.tarea_id == 60]
    assert traslados == [2, 3]


def test_traslado_sin_asignar_es_conflicto():
    respuesta = respuesta_core([1], traslado_a=[1])
    respuesta["items"][0]["traslado_asignado"] = None
    estimaciones = EstimacionesFalsas()
    with pytest.raises(ConfiguracionIncompleta):
        _estimar(_calculo(1), estimaciones, lambda p: respuesta)
    assert estimaciones.guardadas == []


def test_sin_calcular_y_parcial_quedan_como_aviso_y_no_aplica_no():
    respuesta = respuesta_core(
        [1],
        sin_calcular=[{"tarea": "Pintura", "motivo": "falta superficie", "tipo": "dato_faltante"}],
        parcial=True,
        calculo_sin=[{"tarea": "Traslado", "motivo": "falta distancia_km"}],
    )
    estimaciones = EstimacionesFalsas()
    _estimar(_calculo(1), estimaciones, lambda payload: respuesta)
    assert estimaciones.guardadas[0]["aviso"].splitlines() == [
        "Ítem 1: Pintura: falta superficie",
        "Ítem 1: horas por reglas incompletas (faltan datos)",
        "Traslado: Traslado: falta distancia_km",
    ]


def test_retroactiva_sin_horas_no_se_guarda():
    estimaciones = EstimacionesFalsas()
    calculos = CalculosFalsos(_calculo(1))
    with pytest.raises(RetroactivaSinDetalle):
        estimar_calculo(
            1,
            calculos,
            estimaciones,
            lambda _payload: respuesta_core([1]) | {"items": [{"id": 1}]},
            CatalogoFalso(),
            Decimal(0),
            tipo="retroactiva",
        )
    assert estimaciones.guardadas == []


def test_calculo_sin_items_no_guarda():
    estimaciones = EstimacionesFalsas()
    with pytest.raises(CalculoSinItems):
        _estimar(_calculo(0), estimaciones, lambda payload: RESPUESTA)
    assert estimaciones.guardadas == []


def test_calculo_inexistente():
    with pytest.raises(CalculoNoExiste):
        _estimar(None, EstimacionesFalsas(), lambda payload: RESPUESTA)


def test_si_el_core_cae_no_guarda_nada():
    def core(payload):
        raise httpx.ConnectError("no responde")

    estimaciones = EstimacionesFalsas()
    with pytest.raises(ModuloCalculoCaido):
        _estimar(_calculo(2), estimaciones, core)
    assert estimaciones.guardadas == []


def test_el_pedido_al_core_lleva_proporcion_hueco_y_peso_del_item():
    def material(hueco, largo="6"):
        return SimpleNamespace(unidad="barra", hueco=hueco, largo_barra_m=Decimal(largo))

    calculo = _calculo(2)
    calculo.items[0].peso_kg = Decimal("120.5")
    calculo.items[0].materiales = [
        SimpleNamespace(cantidad=Decimal(3), material=material(True)),
        SimpleNamespace(cantidad=Decimal(1), material=material(False)),
        SimpleNamespace(cantidad=Decimal(2), material=SimpleNamespace(
            unidad="unidad", hueco=None, largo_barra_m=None)),
    ]  # fmt: skip
    pedidos = []

    def core(payload):
        pedidos.append(payload)
        return RESPUESTA

    _estimar(calculo, EstimacionesFalsas(), core)

    con_hueco, sin_materiales = pedidos[0]["items"]
    assert con_hueco["proporcion_hueco"] == 0.75
    assert con_hueco["peso_kg"] == 120.5
    assert sin_materiales["proporcion_hueco"] == 0.0 and "peso_kg" not in sin_materiales
