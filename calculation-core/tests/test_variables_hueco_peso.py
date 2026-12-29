"""Variables unificadas (#41 backend), caño hueco vs macizo y recargo del traslado por peso."""

import pytest
from fastapi.testclient import TestClient

from app.application.estimar import CONDICION_INVALIDA, ItemAEstimar, estimar, estimar_calculo
from app.domain.estimacion import Regla
from app.domain.reglas import CAMPOS_PERMITIDOS, cumple, leer_condicion
from app.infrastructure.db.session import get_db
from app.main import app
from tests.test_api_calculo import SesionCalculo, _item

client = TestClient(app)


@pytest.mark.parametrize("viejo", ["ramas", "tipo_escalon", "orientacion", "divisiones"])
def test_variables_viejas_rechazadas(viejo):
    assert viejo not in CAMPOS_PERMITIDOS
    with pytest.raises(ValueError, match="no permitido"):
        leer_condicion(f"{viejo}=1")


@pytest.mark.parametrize(
    "cond",
    ["tramos>=2", "tipo_escalones=chapa_labrada", "inclinacion=inclinada", "tipo_panel=verticales"],
)
def test_variables_nuevas_aceptadas(cond):
    assert leer_condicion(cond)


def test_regla_con_variable_vieja_queda_como_condicion_invalida():
    regla = Regla(0, 5, regla_id=1, tarea="armado", se_cuenta_por="uniones", condicion="ramas=2")
    r = estimar([(regla, None)], 0, item={"uniones": 4})
    assert [o.tipo for o in r.sin_calcular] == [CONDICION_INVALIDA]
    assert r.parcial


@pytest.mark.parametrize("valor,esperado", [("true", True), ("si", True), ("false", False)])
def test_condicion_booleana_true_false(valor, esperado):
    partes = leer_condicion(f"chapa_doble={valor}")
    assert cumple(partes, {"caracteristicas": {"chapa_doble": True}}) is esperado
    assert cumple(partes, {"caracteristicas": {"chapa_doble": False}}) is (not esperado)


def test_booleano_con_valor_que_no_es_booleano_se_rechaza():
    with pytest.raises(ValueError, match="booleano"):
        leer_condicion("chapa_doble=tal_vez")


def test_corte_hueco_vs_macizo_elige_otra_regla():
    # Mismos cortes, dos reglas de la tarea `corte`: la condición decide cuál aplica.
    hueco = Regla(0, 2, regla_id=1, tarea="corte", se_cuenta_por="n_cortes",
                  condicion="proporcion_hueco>=0.5")  # fmt: skip
    macizo = Regla(0, 3, regla_id=2, tarea="corte", se_cuenta_por="n_cortes",
                   condicion="proporcion_hueco<0.5")  # fmt: skip
    base = {"n_cortes": 30}
    r = estimar([(hueco, None), (macizo, None)], 0, item={**base, "proporcion_hueco": 0.8})
    assert [t.regla_id for t in r.detalle] == [1]
    assert r.horas_reglas == pytest.approx(30 * 2 / 60)  # 1 h
    r = estimar([(hueco, None), (macizo, None)], 0, item={**base, "proporcion_hueco": 0.2})
    assert [t.regla_id for t in r.detalle] == [2]
    assert r.horas_reglas == pytest.approx(30 * 3 / 60)  # 1,5 h
    # Sin el dato no se adivina: la tarea queda sin calcular.
    r = estimar([(hueco, None), (macizo, None)], 0, item=base)
    assert not r.detalle and r.parcial


def _traslado(factor_params, pesos):
    regla = Regla(60, 30, regla_id=9, tarea="traslado", se_cuenta_por="km", rubro="traslado",
                  condicion="lleva_colocacion=si")  # fmt: skip
    items = [
        ItemAEstimar(i, {"lleva_colocacion": True, "peso_kg": p}, [(regla, None)])
        for i, p in enumerate(pesos)
    ]
    return estimar_calculo(items, distancia_km=10, parametros=factor_params)


def test_traslado_sin_parametro_no_cambia():
    assert _traslado({}, [500, 1500]).horas_reglas == pytest.approx((60 + 10 * 30) / 60)  # 6 h


def test_traslado_con_peso_recarga_f():
    # 2 t de peso total, factor 0,25 por t → F = 1 + 0,25×2 = 1,5 → 6 h × 1,5 = 9 h
    r = _traslado({"traslado_factor_peso_por_tonelada": "0.25"}, [500, 1500])
    assert r.horas_reglas == pytest.approx(9)
    assert r.calculo.detalle[0].factor_complejidad == pytest.approx(1.5)


def test_traslado_con_parametro_y_sin_peso_no_recarga():
    r = _traslado({"traslado_factor_peso_por_tonelada": "0.25"}, [None, None])
    assert r.horas_reglas == pytest.approx(6)


def test_traslado_parametro_invalido_levanta():
    from app.domain.estimacion import ParametroInvalido

    for malo in ("-1", "mucho"):
        with pytest.raises(ParametroInvalido, match="traslado_factor_peso_por_tonelada"):
            _traslado({"traslado_factor_peso_por_tonelada": malo}, [100])


def test_api_traslado_con_peso(monkeypatch):
    class ConPeso(SesionCalculo):
        def execute(self, sentencia, parametros=None):
            if "from parametro" in str(sentencia).lower():
                from tests.test_api_hu04 import Resultado

                return Resultado(
                    [
                        {"clave": "margen_error_pct", "valor": "10"},
                        {"clave": "traslado_factor_peso_por_tonelada", "valor": "0.5"},
                    ]
                )
            return super().execute(sentencia, parametros)

    app.dependency_overrides[get_db] = ConPeso
    try:
        body = {
            "distancia_km": 10,
            "items": [_item("a", 10, peso_kg=1000), _item("b", 10, peso_kg=1000)],
        }
        r = client.post("/api/v1/estimaciones", json=body).json()
    finally:
        app.dependency_overrides[get_db] = SesionCalculo
    # Traslado base 7 h (6 oficial + 1 peón); 2 t × 0,5 → F = 2 → 14 h
    assert r["calculo"]["horas_reglas"] == pytest.approx(14)


@pytest.mark.parametrize("valor", [-0.1, 1.5])
def test_proporcion_hueco_fuera_de_rango_422(valor):
    body = {"items": [_item("a", 10, proporcion_hueco=valor)], "distancia_km": 1}
    assert client.post("/api/v1/estimaciones", json=body).status_code == 422


def test_proporcion_hueco_valida_200():
    body = {"items": [_item("a", 10, proporcion_hueco=0.7)], "distancia_km": 1}
    assert client.post("/api/v1/estimaciones", json=body).status_code == 200
