import pytest

from app.domain.reglas import DatoInvalido, cantidad_contada, cumple, leer_condicion

ITEM = {
    "cantidad": 1,
    "tipo_trabajo": "escalera",
    "proceso_soldadura": "mig",
    "ancho_m": 2.0,
    "alto_m": 3.0,
    "uniones": 10,
    "caracteristicas": {"escalones": 18, "descansos": 1},
}


def test_total_del_item_se_usa_tal_cual():
    item = {**ITEM, "cantidad": 4}
    assert cantidad_contada(item, "uniones") == 10


def test_medida_de_una_unidad_se_multiplica_por_la_cantidad():
    item = {**ITEM, "cantidad": 3}
    assert cantidad_contada(item, "ancho_m") == 6


def test_caracteristica_de_una_unidad_se_multiplica_por_la_cantidad():
    item = {**ITEM, "cantidad": 2}
    assert cantidad_contada(item, "escalones") == 36
    assert cantidad_contada(item, "descansos") == 2


def test_si_falta_el_dato_devuelve_none_y_no_cero():
    assert cantidad_contada(ITEM, "perforaciones") is None
    assert cantidad_contada(ITEM, "metros_soldadura") is None


def test_traslado_usa_la_distancia_del_calculo():
    assert cantidad_contada(ITEM, "km", distancia_km=12) == 12
    assert cantidad_contada(ITEM, "km") is None


@pytest.mark.parametrize("campo", ["n_cortes", "perforaciones", "metros_soldadura"])
def test_los_campos_nuevos_se_usan_tal_cual(campo):
    item = {**ITEM, "cantidad": 5, campo: 7}
    assert cantidad_contada(item, campo) == 7


def test_superficie_se_calcula_si_el_backend_no_la_manda():
    item = {**ITEM, "cantidad": 2}
    assert cantidad_contada(item, "superficie_m2") == pytest.approx(12)


def test_nombres_de_las_planillas():
    item = {
        **ITEM,
        "cantidad": 6,
        "n_cortes": 5,
        "superficie_m2": 4.5,
        "peso_kg": 20,
        "cant_herrajes": 3,
    }
    assert cantidad_contada(item, "cortes") == 5
    assert cantidad_contada(item, "puntos de unión") == 10
    assert cantidad_contada(item, "m²") == 4.5
    assert cantidad_contada(item, "kilos") == 20
    assert cantidad_contada(item, "herrajes") == 3
    assert cantidad_contada(item, "piezas") == 6


def test_condicion_vacia_siempre_cumple():
    assert cumple([], ITEM)


def test_condicion_que_se_cumple():
    partes = leer_condicion("tipo_trabajo=escalera")
    assert cumple(partes, ITEM) is True


def test_condicion_que_no_se_cumple():
    # La regla es de escalera pero el ítem es un portón: no aplica.
    partes = leer_condicion("tipo_trabajo=escalera")
    assert cumple(partes, {**ITEM, "tipo_trabajo": "porton"}) is False


def test_alternativas_con_pipe():
    partes = leer_condicion("proceso_soldadura=mig|tig")
    assert cumple(partes, {**ITEM, "proceso_soldadura": "mig"}) is True
    assert cumple(partes, {**ITEM, "proceso_soldadura": "tig"}) is True
    assert cumple(partes, {**ITEM, "proceso_soldadura": "electrodo"}) is False


def test_varias_condiciones_con_punto_y_coma():
    partes = leer_condicion("tipo_trabajo=porton; proceso_soldadura=mig|tig")
    assert cumple(partes, {"tipo_trabajo": "porton", "proceso_soldadura": "mig"}) is True
    # Falla una de las condiciones (AND): no cumple.
    assert cumple(partes, {"tipo_trabajo": "porton", "proceso_soldadura": "electrodo"}) is False
    assert cumple(partes, {"tipo_trabajo": "reja", "proceso_soldadura": "mig"}) is False


def test_comparaciones_numericas():
    item = {**ITEM, "n_cortes": 10, "perforaciones": 5, "metros_soldadura": 3.5}
    assert cumple(leer_condicion("n_cortes>0"), item) is True
    assert cumple(leer_condicion("n_cortes>=10"), item) is True
    assert cumple(leer_condicion("n_cortes<20"), item) is True
    assert cumple(leer_condicion("n_cortes<=10"), item) is True
    assert cumple(leer_condicion("perforaciones!=0"), item) is True
    assert cumple(leer_condicion("metros_soldadura>=3.5"), item) is True
    # No cumple.
    assert cumple(leer_condicion("n_cortes>10"), item) is False
    assert cumple(leer_condicion("n_cortes<10"), item) is False


def test_condicion_con_dato_faltante_no_cumple():
    # perforaciones no está en ITEM: un dato vacío/inexistente nunca satisface.
    assert cumple(leer_condicion("perforaciones>0"), ITEM) is False
    assert cumple(leer_condicion("tipo_hoja=reja"), ITEM) is False


def test_campo_no_permitido_falla():
    with pytest.raises(ValueError, match="campo no permitido"):
        leer_condicion("password=admin")


def test_condicion_mal_escrita_falla():
    with pytest.raises(ValueError):
        leer_condicion("ancho_m <> 3")


def test_comparacion_numerica_en_campo_no_numerico_falla():
    with pytest.raises(ValueError, match="solo aplica a campos numéricos"):
        leer_condicion("tipo_trabajo>porton")


def test_booleanos_se_escriben_si_o_no():
    assert cumple(leer_condicion("lleva_colocacion=si"), {"lleva_colocacion": True})
    assert cumple(leer_condicion("lleva_colocacion=no"), {"lleva_colocacion": False})
    assert not cumple(leer_condicion("lleva_colocacion=si"), {"lleva_colocacion": False})
    assert not cumple(leer_condicion("lleva_colocacion=no"), {"lleva_colocacion": None})
    with pytest.raises(ValueError):
        leer_condicion("lleva_colocacion=banana")


def test_campo_numerico_con_igual_pide_numero_y_nan_se_rechaza():
    with pytest.raises(ValueError):
        leer_condicion("uniones=mucho")
    with pytest.raises(ValueError):
        leer_condicion("uniones<=nan")
    with pytest.raises(ValueError):
        leer_condicion("uniones>inf")


def test_dato_que_no_es_numero_no_cumple_ni_rompe():
    partes = leer_condicion("escalones>=2")
    assert not cumple(partes, {"caracteristicas": {"escalones": "muchos"}})
    assert not cumple(partes, {"caracteristicas": {"escalones": True}})
    assert not cumple(leer_condicion("tipo_hoja=lisa"), {"tipo_hoja": ""})
    assert cantidad_contada({"caracteristicas": {"escalones": "muchos"}}, "escalones") is None


def test_distinto_de_varias_alternativas_es_ninguna_de_ellas():
    partes = leer_condicion("proceso_soldadura!=mig|tig")
    assert cumple(partes, {"proceso_soldadura": "electrodo"})
    assert not cumple(partes, {"proceso_soldadura": "tig"})
    assert not cumple(partes, {})


def test_alias_metros_de_soldadura():
    item = {**ITEM, "cantidad": 3, "metros_soldadura": 12.5}
    assert cantidad_contada(item, "metros de soldadura") == 12.5
    assert cantidad_contada(item, "metros soldadura") == 12.5


def test_cantidad_cero_da_q_cero():
    assert cantidad_contada({"cantidad": 0}, "unidad") == 0
    assert cantidad_contada({"cantidad": 0, "ancho_m": 2}, "ancho_m") == 0


@pytest.mark.parametrize(
    "item,campo,km",
    [
        ({"cantidad": -1, "ancho_m": 2}, "ancho_m", None),
        ({"cantidad": 1}, "km", -3),
    ],
)
def test_cantidad_o_distancia_negativa_es_error(item, campo, km):
    with pytest.raises(DatoInvalido):
        cantidad_contada(item, campo, distancia_km=km)
