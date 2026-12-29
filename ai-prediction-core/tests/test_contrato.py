"""Tests de lo que conecta el k-NN con el resto: contrato de datos, caso de uso y API."""

import pytest

from app.application.factor_analogia import PedidoInvalido, calcular_factor
from app.domain.knn import Config, distancia, estimar_factor
from app.evaluacion.sinteticos import CANTIDADES_POR_DEFECTO, generar_historial

# Valores cerrados del contrato (modelos.py de delmonte_ia).
PROCESOS = {"electrodo", "mig", "tig"}
CORDONES = {"puntos", "cordon_continuo", "todo_el_contorno"}
TERMINACIONES = {"antioxido", "antioxido_esmalte", "galvanizado_afuera", "sin_terminacion"}
TERCERIZADOS = {"corte_perforado", "plegado", "galvanizado", "motor", "otro"}


def _item(id_, **extra):
    return {
        "id": id_,
        "tipo_trabajo": "porton",
        "peso_kg": 100.0,
        "uniones": 16,
        "ancho_m": 3.0,
        "alto_m": 2.0,
        **extra,
    }


# --------------------------------------------------------- tercerizado (bug arreglado)
def test_tercerizado_como_lista_no_rompe():
    hist = [
        {"item": _item(i, tercerizado=["corte_perforado"]), "horas_reales": 30, "horas_reglas": 26}
        for i in (1, 2, 3)
    ]
    r = estimar_factor(_item(99, tercerizado=["plegado"]), hist)
    assert r["usa_knn"]


@pytest.mark.parametrize(
    "a, b, esperado",
    [
        ([], [], 0.0),
        (["plegado"], ["plegado"], 0.0),
        (["plegado"], ["corte_perforado"], 1.0),
        (["plegado", "corte_perforado"], ["plegado"], 0.5),
    ],
)
def test_distancia_entre_listas(a, b, esperado):
    cfg = Config(pesos={"tercerizado": 1.0})
    d, _ = distancia({"tercerizado": a}, {"tercerizado": b}, cfg)
    assert d == pytest.approx(esperado)


# --------------------------------------------------------- datos ficticios
def test_ficticios_usan_los_valores_del_contrato():
    for e in generar_historial():
        it = e["item"]
        assert it["proceso_soldadura"] in PROCESOS
        assert it["tipo_cordon"] in CORDONES
        assert it["terminacion"] in TERMINACIONES
        assert set(it["tercerizado"]) <= TERCERIZADOS
        assert it["complejidad"] in (1, 2, 3)
        assert e["ficticio"] is True


def test_ficticios_cubren_todos_los_tipos_y_son_reproducibles():
    h = generar_historial()
    assert {e["item"]["tipo_trabajo"] for e in h} == set(CANTIDADES_POR_DEFECTO)
    assert h == generar_historial()  # misma semilla, mismos datos


def test_hay_tipos_con_y_sin_knn_para_la_demo():
    h = generar_historial()

    def resultado(tipo):
        i = next(n for n, e in enumerate(h) if e["item"]["tipo_trabajo"] == tipo)
        return estimar_factor(h[i]["item"], h[:i] + h[i + 1 :])

    assert resultado("porton")["usa_knn"]  # muchos portones: corrige
    assert not resultado("banco")["usa_knn"]  # 2 bancos: solo reglas


# --------------------------------------------------------- caso de uso
def test_caso_de_uso_rechaza_item_sin_tipo():
    with pytest.raises(PedidoInvalido):
        calcular_factor({"id": 1}, [])


# --------------------------------------------------------- API (necesita fastapi y httpx)
def test_api_factor_analogia():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app.main import app

    cliente = TestClient(app)
    h = generar_historial({"porton": 10})
    pedido = {"item": h[0]["item"], "historial": h[1:]}
    r = cliente.post("/api/v1/factor-analogia", json=pedido)
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["usa_knn"] is True
    assert 0.5 <= cuerpo["factor_analogia"] <= 2.0
    assert len(cuerpo["referencias"]) == 3
    assert "factores_por_tarea" in cuerpo

    sin_tipo = cliente.post(
        "/api/v1/factor-analogia", json={"item": {"tipo_trabajo": ""}, "historial": []}
    )
    assert sin_tipo.status_code == 422
    assert isinstance(sin_tipo.json()["detail"], str)  # formato de error {"detail": "mensaje"}
