from decimal import Decimal
from types import SimpleNamespace

import httpx

from app.application.aplicar_knn import Comparable
from app.application.aplicar_knn import aplicar_knn as aplicar
from app.application.estimar_calculo import estimar_calculo

MARGEN = Decimal("10")
# Una tarea de soldadura: 20 h de oficial, rango 18 a 24 h.
SOLDADURA = {
    "regla_id": 5,
    "tarea": "Soldadura",
    "horas": 20,
    "horas_por_rol": {"oficial": 20, "medio_oficial": 0, "peon": 0},
    "horas_min": 18,
    "horas_max": 24,
}
RESPUESTA_CORE = {
    "items": [{"id": 1, "detalle": [SOLDADURA], "sin_calcular": [], "traslado_asignado": None}],
    "calculo": {"detalle": [], "sin_calcular": []},
}
CON_KNN = {
    "usa_knn": True,
    "factor_analogia": 1.15,
    "confianza": "media",
    "comparables": 4,
    "version_modelo": "knn-1 k=3",
    "referencias": [
        {"item_historico_id": 12, "posicion": 1, "similitud": 0.82, "ratio": 1.21},
        {"item_historico_id": 13, "posicion": 2, "similitud": 0.7, "ratio": 1.1},
        {"item_historico_id": 99, "posicion": 3, "similitud": 0.6, "ratio": 1.0},  # no estaba
    ],
}
SIN_KNN = {"usa_knn": False, "factor_analogia": 1, "confianza": "baja", "comparables": 1}


class CalculosFalsos:
    def obtener(self, calculo_id):
        item = SimpleNamespace(
            id=1, nro_item=1, tipo_trabajo_id=1, cantidad=1, tercerizado=[], caracteristicas={},
            complejidad="intermedio",
        )  # fmt: skip
        return SimpleNamespace(id=1, items=[item], distancia_km=None)


class EstimacionesFalsas:
    def crear(self, **datos):
        return datos


class CatalogoFalso:
    def codigos_de_tipo_trabajo(self):
        return {1: "porton"}

    def tarea_por_regla(self):
        return {5: 50}

    def roles_por_clave(self):
        return {"oficial": 1, "medio_oficial": 2, "peon": 3}

    def version_reglas(self):
        return "reglas-v1"


def _historico(id_, calculo_id=10, reglas=Decimal("26"), por_tarea=None):
    item = SimpleNamespace(
        id=id_, tercerizado=[], caracteristicas={}, cantidad=1, complejidad="complejo"
    )
    return Comparable(item, calculo_id, Decimal("31.5"), reglas, por_tarea or {})


class HistorialFalso:
    def __init__(self, comparables):
        self.comparables_ = comparables

    def comparables(self, tipo_trabajo_id, calculo_id):
        return self.comparables_


def _estimar(ia, historial=None, retroactiva=None, nombres_tarea=None):
    historial = historial or HistorialFalso([_historico(12), _historico(13)])

    def knn(calculo, detalles, margen, tipos):
        return aplicar(
            calculo, detalles, margen, tipos,
            ia=ia, historial=historial, pedir_retroactiva=retroactiva or (lambda id_obra: None),
            nombres_tarea=nombres_tarea,
        )  # fmt: skip

    return estimar_calculo(
        1, CalculosFalsos(), EstimacionesFalsas(), lambda p: RESPUESTA_CORE, CatalogoFalso(),
        MARGEN, knn=knn,
    )  # fmt: skip


def test_con_knn_el_factor_va_antes_del_margen():
    pedidos = []
    guardada = _estimar(lambda payload: pedidos.append(payload) or CON_KNN)

    ((item_id, d),) = guardada["detalles"]
    assert d.horas_reglas == Decimal("20.00")  # las horas por reglas quedan sin tocar
    assert d.factor_analogia == Decimal("1.15")
    assert d.horas_sugeridas == Decimal("25.30")  # 20 × 1,15 = 23 y después el 10 % de margen
    assert (d.horas_min, d.horas_max) == (Decimal("20.70"), Decimal("27.60"))  # sin factor_min/max
    assert d.metodo == "reglas_knn"
    assert guardada["metodo"] == "reglas_knn"
    assert guardada["version_modelo"] == "knn-1 k=3"
    assert guardada["confianza"] == "media"
    assert guardada["aviso"] is None
    assert guardada["total_horas"] == Decimal("25.30")
    # La IA recibe los comparables con sus horas reales y por reglas (sin margen)
    assert pedidos[0]["item"]["id"] == 1
    assert [h["item"]["id"] for h in pedidos[0]["historial"]] == [12, 13]
    assert pedidos[0]["historial"][0]["horas_reales"] == 31.5
    assert pedidos[0]["historial"][0]["horas_reglas"] == 26.0


def test_guarda_los_vecinos_que_estaban_en_el_pedido():
    guardada = _estimar(lambda payload: CON_KNN)

    assert [(r.item_id, r.item_historico_id, r.posicion) for r in guardada["referencias"]] == [
        (1, 12, 1),
        (1, 13, 2),
    ]
    assert guardada["referencias"][0].similitud == Decimal("0.82")
    assert guardada["referencias"][0].ratio == Decimal("1.21")


def test_sin_knn_se_queda_con_las_reglas_y_avisa():
    guardada = _estimar(lambda payload: SIN_KNN)

    ((_, d),) = guardada["detalles"]
    assert d.horas_sugeridas == Decimal("22.00")  # 20 × 1,10: solo el margen
    assert d.factor_analogia is None
    assert d.metodo == "reglas"
    assert guardada["metodo"] == "reglas"
    assert guardada["confianza"] == "por_parametros"  # no "baja"
    assert guardada["referencias"] == []
    assert guardada["version_modelo"] is None
    assert guardada["aviso"] == (
        "Ítem 1: No se usó k-NN: hay 1 trabajo de tipo porton para comparar y se necesitan 3."
    )


def test_si_la_ia_no_responde_la_estimacion_sigue_y_avisa():
    def ia_caida(payload):
        raise httpx.ConnectError("caída")

    guardada = _estimar(ia_caida)

    assert guardada["detalles"][0][1].horas_sugeridas == Decimal("22.00")
    assert guardada["metodo"] == "reglas"
    assert guardada["aviso"] == "Ítem 1: No se usó k-NN: el módulo de IA no respondió"


def test_sin_ia_configurada_es_como_si_no_respondiera():
    guardada = _estimar(None)

    assert guardada["aviso"] == "Ítem 1: No se usó k-NN: el módulo de IA no respondió"


def test_respuesta_rara_de_la_ia_es_como_si_no_respondiera():
    guardada = _estimar(lambda payload: {"algo": "raro"})

    assert guardada["detalles"][0][1].horas_sugeridas == Decimal("22.00")
    assert "el módulo de IA no respondió" in guardada["aviso"]


def test_si_a_una_obra_le_falta_la_retroactiva_se_pide_y_se_vuelve_a_buscar():
    class Historial:
        def __init__(self):
            self.pedida = False

        def comparables(self, tipo_trabajo_id, calculo_id):
            reglas = Decimal("26") if self.pedida else None
            return [_historico(12, calculo_id=10, reglas=reglas), _historico(13, 11)]

    historial = Historial()
    pedidas = []

    def retroactiva(id_obra):
        pedidas.append(id_obra)
        historial.pedida = True

    pedidos = []
    _estimar(lambda p: pedidos.append(p) or CON_KNN, historial, retroactiva)

    assert pedidas == [10]
    assert [h["item"]["id"] for h in pedidos[0]["historial"]] == [12, 13]


def test_los_comparables_sin_horas_por_reglas_no_van_a_la_ia():
    historial = HistorialFalso([_historico(12, reglas=None), _historico(13)])
    pedidos = []
    _estimar(lambda p: pedidos.append(p) or SIN_KNN, historial)

    assert [h["item"]["id"] for h in pedidos[0]["historial"]] == [13]


def test_la_complejidad_va_a_la_ia_como_numero():
    pedidos = []
    _estimar(lambda p: pedidos.append(p) or SIN_KNN)

    assert pedidos[0]["item"]["complejidad"] == 2  # intermedio
    assert [h["item"]["complejidad"] for h in pedidos[0]["historial"]] == [3, 3]  # complejo


def test_el_aviso_usa_el_plural_cuando_hay_mas_de_un_trabajo():
    guardada = _estimar(lambda payload: {**SIN_KNN, "comparables": 2})

    assert guardada["aviso"] == (
        "Ítem 1: No se usó k-NN: hay 2 trabajos de tipo porton para comparar y se necesitan 3."
    )


def test_el_factor_de_la_tarea_se_usa_en_sus_filas_y_el_general_en_las_otras():
    respuesta = {
        **CON_KNN,
        "factor_min": 1.1,
        "factor_max": 1.3,
        "factores_por_tarea": {
            "soldadura": {"factor_analogia": 1.4, "factor_min": 1.2, "factor_max": 1.6},
        },
    }
    por_tarea = _estimar(lambda p: respuesta, nombres_tarea={50: "soldadura"})["detalles"][0][1]
    assert por_tarea.factor_analogia == Decimal("1.4")
    assert por_tarea.horas_sugeridas == Decimal("30.80")  # 20 × 1,4 × 1,10
    assert por_tarea.horas_min <= por_tarea.horas_sugeridas <= por_tarea.horas_max
    assert (por_tarea.horas_min, por_tarea.horas_max) == (Decimal("26.40"), Decimal("35.20"))

    general = _estimar(lambda p: respuesta, nombres_tarea={50: "pintura"})["detalles"][0][1]
    assert general.factor_analogia == Decimal("1.15")
    assert general.horas_sugeridas == Decimal("25.30")
    assert (general.horas_min, general.horas_max) == (Decimal("24.20"), Decimal("28.60"))


def test_el_rango_de_la_estimacion_suma_el_de_las_filas():
    respuesta = {**CON_KNN, "factor_min": 1.1, "factor_max": 1.3}
    guardada = _estimar(lambda p: respuesta)
    assert (guardada["horas_min"], guardada["horas_max"]) == (Decimal("24.20"), Decimal("28.60"))


def test_por_tarea_del_historial_va_a_la_ia():
    historial = HistorialFalso(
        [
            _historico(12, por_tarea={"soldadura": (Decimal("12"), Decimal("9.5"))}),
            _historico(13),
        ]
    )
    pedidos = []
    _estimar(lambda p: pedidos.append(p) or SIN_KNN, historial)

    assert pedidos[0]["historial"][0]["por_tarea"] == {
        "soldadura": {"horas_reales": 12.0, "horas_reglas": 9.5}
    }
    assert "por_tarea" not in pedidos[0]["historial"][1]
    assert pedidos[0]["historial"][0]["registro_completo"] is True
    assert pedidos[0]["historial"][0]["es_medido"] is True
