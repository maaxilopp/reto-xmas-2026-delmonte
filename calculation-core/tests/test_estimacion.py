import pytest

from app.application.estimar import ItemAEstimar, estimar, estimar_calculo
from app.domain.estimacion import (
    ParametroInvalido,
    Regla,
    factores_rango_soldadura,
    horas_con_rango,
    horas_por_reglas,
    horas_por_rol,
    horas_sugeridas,
    sumar_por_rol,
)
from app.infrastructure.db.lectura_reglas import LectorReglasDb

ITEM = {"cantidad": 1, "uniones": 10, "ancho_m": 2.0, "alto_m": 3.0}
PARAMETROS_RANGO = {
    "rango_min_electrodo": "0.75",
    "rango_max_electrodo": "1.5",
    "rango_min_mig": "0.83",
    "rango_max_mig": "1.25",
    "rango_min_tig": "0.81",
    "rango_max_tig": "1.3",
}


def test_horas_por_reglas():
    # (30 + 10 uniones × 8 min) × 1,5 = 165 min = 2,75 h
    regla = Regla(tiempo_fijo_min=30, minutos_por_unidad=8, factor_complejidad=1.5)
    assert horas_por_reglas(regla, 10) == pytest.approx(2.75)


def test_cantidad_negativa_falla():
    with pytest.raises(ValueError):
        horas_por_reglas(Regla(0, 8), -1)


def test_margen_sobre_horas():
    assert horas_sugeridas(10, 10) == pytest.approx(11)


def test_q_sale_del_dato_que_cuenta_la_regla():
    # 30 + 10 uniones × 8 min = 110 min = 1,8333 h
    regla = Regla(30, 8, se_cuenta_por="uniones", regla_id=1, tarea="soldadura")
    resultado = estimar([(regla, 999)], 0, item=ITEM)
    assert resultado.horas_reglas == pytest.approx(110 / 60)
    assert resultado.detalle[0].cantidad == 10
    assert resultado.sin_calcular == []


def test_dato_por_unidad_se_multiplica_por_la_cantidad():
    regla = Regla(0, 10, se_cuenta_por="ancho_m")
    resultado = estimar([(regla, None)], 0, item={**ITEM, "cantidad": 4})
    # 2 m × 4 unidades × 10 min = 80 min
    assert resultado.detalle[0].cantidad == 8
    assert resultado.horas_reglas == pytest.approx(80 / 60)


def test_si_falta_el_dato_no_se_calcula_y_se_informa():
    regla = Regla(30, 8, se_cuenta_por="perforaciones", regla_id=7, tarea="corte")
    resultado = estimar([(regla, None)], 0, item=ITEM)
    assert resultado.horas_reglas == 0
    assert resultado.horas_por_tarea == []
    assert resultado.detalle == []
    assert resultado.sin_calcular[0].regla_id == 7
    assert "perforaciones" in resultado.sin_calcular[0].motivo


def test_sin_item_no_se_puede_contar():
    regla = Regla(30, 8, se_cuenta_por="uniones", regla_id=1)
    resultado = estimar([(regla, None)], 0)
    assert resultado.horas_reglas == 0
    assert resultado.sin_calcular[0].regla_id == 1


def test_regla_manual_sin_se_cuenta_por_usa_la_cantidad():
    regla = Regla(30, 8, factor_complejidad=1.5)
    resultado = estimar([(regla, 10)], 10)
    assert resultado.horas_reglas == pytest.approx(2.75)
    assert resultado.horas_sugeridas == pytest.approx(3.025)


def test_regla_inactiva_no_participa():
    regla = Regla(30, 8, se_cuenta_por="uniones", tarea="soldadura", regla_id=1, activa=False)
    resultado = estimar([(regla, None)], 0, item=ITEM)
    assert resultado.horas_reglas == 0
    assert resultado.detalle == []
    # Una regla inactiva no aplica: no es un dato faltante, el ítem no queda parcial.
    assert resultado.no_aplica[0].tipo == "inactiva"
    assert resultado.parcial is False


def test_regla_cuya_condicion_no_se_cumple_no_participa():
    # Regla de escalera sobre un portón: no debe calcular.
    regla = Regla(
        30,
        8,
        se_cuenta_por="uniones",
        tarea="soldadura",
        condicion="tipo_trabajo=escalera",
    )
    item_porton = {**ITEM, "tipo_trabajo": "porton"}
    resultado = estimar([(regla, None)], 0, item=item_porton)
    assert resultado.horas_reglas == 0
    assert resultado.detalle == []
    assert resultado.no_aplica[0].tipo == "condicion_no_cumple"
    assert resultado.no_aplica[0].condicion == "tipo_trabajo=escalera"
    # La tarea se informa sin regla aplicable, pero el ítem no es parcial.
    assert [(o.tarea, o.tipo) for o in resultado.sin_calcular] == [("soldadura", "sin_regla")]
    assert resultado.parcial is False


def test_regla_con_condicion_que_se_cumple_participa():
    # Misma regla de escalera, pero el ítem sí es escalera: calcula.
    # (30 + 10 uniones × 8 min) / 60 = 110/60 h
    regla = Regla(
        30,
        8,
        se_cuenta_por="uniones",
        tarea="soldadura",
        condicion="tipo_trabajo=escalera",
    )
    item_escalera = {**ITEM, "tipo_trabajo": "escalera"}
    resultado = estimar([(regla, None)], 0, item=item_escalera)
    assert resultado.horas_reglas == pytest.approx(110 / 60)
    assert resultado.sin_calcular == []


def test_gana_la_regla_mas_especifica():
    # Dos reglas de la misma tarea aplican: gana la que tiene más condiciones.
    generica = Regla(
        0,
        1,
        se_cuenta_por="uniones",
        tarea="soldadura",
        regla_id=1,
        condicion="proceso_soldadura=mig",
    )
    especifica = Regla(
        0,
        2,
        se_cuenta_por="uniones",
        tarea="soldadura",
        regla_id=2,
        condicion="tipo_trabajo=porton; proceso_soldadura=mig",
    )
    item = {**ITEM, "tipo_trabajo": "porton", "proceso_soldadura": "mig"}
    # Se usa la específica: 10 uniones × 2 min = 20 min = 0.3333 h (no 10 min de la genérica).
    resultado = estimar(
        [(generica, None), (especifica, None)],
        0,
        item=item,
        parametros=PARAMETROS_RANGO,
    )
    assert len(resultado.detalle) == 1
    assert resultado.detalle[0].regla_id == 2
    assert resultado.horas_reglas == pytest.approx(20 / 60)


def test_empate_de_especificidad_informa_ambiguedad():
    # Dos reglas de la misma tarea, ambas con 1 condición: empate → no se elige ninguna.
    r1 = Regla(
        0,
        1,
        se_cuenta_por="uniones",
        tarea="soldadura",
        regla_id=1,
        condicion="proceso_soldadura=mig",
    )
    r2 = Regla(
        0,
        2,
        se_cuenta_por="uniones",
        tarea="soldadura",
        regla_id=2,
        condicion="tipo_trabajo=porton",
    )
    item = {**ITEM, "tipo_trabajo": "porton", "proceso_soldadura": "mig"}
    resultado = estimar([(r1, None), (r2, None)], 0, item=item)
    assert resultado.horas_reglas == 0
    assert resultado.detalle == []
    assert any("ambigüedad" in o.motivo for o in resultado.sin_calcular)


def test_condicion_mal_formada_se_informa_sin_evaluar():
    regla = Regla(
        0, 1, se_cuenta_por="uniones", tarea="soldadura", regla_id=1, condicion="ancho_m <> 3"
    )
    resultado = estimar([(regla, None)], 0, item=ITEM)
    assert resultado.detalle == []
    assert any("condición inválida" in o.motivo for o in resultado.sin_calcular)


def test_cantidad_negativa_del_item_se_informa_sin_romper():
    regla = Regla(10, 2, regla_id=1, se_cuenta_por="escalones", tarea="armado")
    resultado = estimar([(regla, None)], 0, item={"caracteristicas": {"escalones": -3}})
    assert resultado.detalle == []
    assert resultado.sin_calcular[0].motivo == "la cantidad no es válida"
    assert resultado.horas_reglas == 0


# ---------------------------------------------------------------------------
# Horas por rol (modelo de #4)
# ---------------------------------------------------------------------------


def test_tres_roles_con_minutos_distintos():
    # T=60 al oficial. 6 u: oficial (60+6*10)/60=2, medio (6*6)/60=0.6, peón (6*4)/60=0.4
    regla = Regla(60, 20, minutos_por_rol={"oficial": 10, "medio_oficial": 6, "peon": 4})
    assert horas_por_rol(regla, 6) == pytest.approx(
        {"oficial": 2, "medio_oficial": 0.6, "peon": 0.4}
    )
    assert list(horas_por_rol(regla, 6)) == ["oficial", "medio_oficial", "peon"]


def test_ejemplo_del_ticket():
    # T=30, 10 uniones, oficial 8, peón 3, F=1: oficial (30+80)/60=110/60, peón 30/60
    regla = Regla(30, 11, minutos_por_rol={"oficial": 8, "peon": 3})
    assert horas_por_rol(regla, 10) == pytest.approx({"oficial": 110 / 60, "peon": 30 / 60})


def test_rol_que_no_participa_no_aparece():
    # medio oficial con 0 min/u: no se inventa. oficial 5*2/60, peón 5*1/60
    regla = Regla(0, 3, minutos_por_rol={"oficial": 2, "medio_oficial": 0, "peon": 1})
    assert "medio_oficial" not in horas_por_rol(regla, 5)


def test_t_va_al_medio_oficial_si_oficial_no_participa():
    # T=30 al medio oficial: (30+4*3)/60=0.7; peón 4*2/60
    regla = Regla(30, 5, minutos_por_rol={"oficial": 0, "medio_oficial": 3, "peon": 2})
    assert horas_por_rol(regla, 4) == pytest.approx({"medio_oficial": 0.7, "peon": 8 / 60})


def test_solo_tiempo_fijo_va_al_oficial():
    # T=45 y ningún rol con minutos por unidad: oficial 45/60
    regla = Regla(45, 0, minutos_por_rol={})
    assert horas_por_rol(regla, 7) == {"oficial": 0.75}
    assert horas_por_rol(Regla(0, 0, minutos_por_rol={}), 7) == {}


def test_factor_de_complejidad_aplica_a_todos_los_roles():
    # F=1.5: oficial (10+2*5)*1.5/60=0.5, peón (2*5)*1.5/60=0.25
    regla = Regla(10, 10, 1.5, minutos_por_rol={"oficial": 5, "peon": 5})
    assert horas_por_rol(regla, 2) == pytest.approx({"oficial": 0.5, "peon": 0.25})


def test_totales_por_rol_entre_varias_tareas():
    # armado: oficial (0+10*6)/60=1, peón 10*3/60=0.5; soldadura: oficial 30/60=0.5
    armado = Regla(0, 9, regla_id=1, tarea="armado", minutos_por_rol={"oficial": 6, "peon": 3})
    soldadura = Regla(30, 0, regla_id=2, tarea="soldadura", minutos_por_rol={})
    r = estimar([(armado, 10), (soldadura, 1)], 0)
    assert [t.horas_por_rol for t in r.detalle] == [{"oficial": 1, "peon": 0.5}, {"oficial": 0.5}]
    assert r.horas_por_rol == pytest.approx({"oficial": 1.5, "peon": 0.5})


def test_regla_manual_sin_roles_no_inventa_rol():
    assert horas_por_rol(Regla(30, 8), 10) == {}


def test_la_suma_de_los_roles_es_la_hora_total():
    # T=30, 10 u, minutos 8+3=11, F=1.2: total (30+110)*1.2/60=2.8
    regla = Regla(30, 11, 1.2, minutos_por_rol={"oficial": 8, "peon": 3})
    assert sum(horas_por_rol(regla, 10).values()) == pytest.approx(horas_por_reglas(regla, 10))


def test_cantidad_negativa_por_rol_falla():
    with pytest.raises(ValueError):
        horas_por_rol(Regla(0, 1, minutos_por_rol={"oficial": 1}), -1)


def test_sumar_por_rol_de_dos_items():
    # oficial 1+2=3, medio oficial solo 0.5, peón 0.25
    a = {"oficial": 1, "peon": 0.25}
    b = {"oficial": 2, "medio_oficial": 0.5}
    assert sumar_por_rol([a, b]) == {"oficial": 3, "medio_oficial": 0.5, "peon": 0.25}
    assert sumar_por_rol([]) == {}


def test_horas_de_la_tarea_son_la_suma_de_sus_roles():
    # minutos_por_unidad (99) no coincide con los roles: manda la suma de roles.
    # oficial (30+10*8)/60=110/60, peón 10*3/60=30/60 → tarea 140/60
    regla = Regla(30, 99, minutos_por_rol={"oficial": 8, "peon": 3})
    r = estimar([(regla, 10)], 0)
    assert r.detalle[0].horas == pytest.approx(140 / 60)
    assert r.horas_reglas == pytest.approx(sum(r.horas_por_rol.values()))


# ---------------------------------------------------------------------------
# Rango mínimo–máximo por reglas y por rol (HU14)
# ---------------------------------------------------------------------------


def test_ejemplo_de_rango_electrodo_calculado_a_mano():
    # Fórmula aprobada: T = 15 min, Q = 40 uniones, C = 5 min, F = 1, electrodo.
    # Normal: (15 + 40×5)/60 = 3,58 h; mínimo: (15 + 40×5×0,75)/60 = 2,75 h;
    # máximo: (15 + 40×5×1,5)/60 = 5,25 h.
    regla = Regla(15, 5, se_cuenta_por="uniones", tarea="soldadura", regla_id=1)
    resultado = estimar(
        [(regla, None)],
        0,
        item={"uniones": 40, "proceso_soldadura": "electrodo"},
        parametros=PARAMETROS_RANGO,
    )
    assert resultado.horas_reglas == pytest.approx(3.58, abs=0.01)
    assert resultado.horas_min == pytest.approx(2.75)
    assert resultado.horas_max == pytest.approx(5.25)
    tarea = resultado.detalle[0]
    assert tarea.horas == pytest.approx(215 / 60)
    assert tarea.horas_min == pytest.approx(165 / 60)
    assert tarea.horas_max == pytest.approx(315 / 60)
    assert tarea.rango_min == pytest.approx(0.75)
    assert tarea.rango_max == pytest.approx(1.5)
    assert tarea.horas_por_rol == {}
    assert "rango_min_electrodo" in tarea.explicacion
    assert "rango_max_electrodo" in tarea.explicacion


def test_rango_por_rol_con_preparacion_en_el_rol_de_mayor_categoria():
    # T = 30 al oficial, 10 uniones, oficial 8 min y peón 3 min, F = 1, MIG.
    # Normal: oficial (30 + 10×8)/60 = 110/60; peón (10×3)/60 = 0,5.
    # Mínimo: oficial (30 + 10×8×0,83)/60; peón (10×3×0,83)/60.
    # Máximo: oficial (30 + 10×8×1,25)/60; peón (10×3×1,25)/60.
    regla = Regla(
        30,
        11,
        se_cuenta_por="uniones",
        tarea="soldadura",
        regla_id=1,
        minutos_por_rol={"oficial": 8, "peon": 3},
    )
    resultado = estimar(
        [(regla, None)],
        0,
        item={"uniones": 10, "proceso_soldadura": "MIG"},
        parametros=PARAMETROS_RANGO,
    )
    tarea = resultado.detalle[0]
    assert tarea.horas_por_rol == pytest.approx({"oficial": 110 / 60, "peon": 30 / 60})
    assert tarea.horas_min == pytest.approx((96.4 + 24.9) / 60)
    assert tarea.horas_max == pytest.approx((130 + 37.5) / 60)

    # Cada rol cumple mínimo ≤ normal ≤ máximo y la preparación no se movió del oficial.
    assert (30 + 80 * 0.83) / 60 <= tarea.horas_por_rol["oficial"]
    assert tarea.horas_por_rol["oficial"] <= (30 + 80 * 1.25) / 60
    assert (10 * 3 * 0.83) / 60 <= tarea.horas_por_rol["peon"]
    assert tarea.horas_por_rol["peon"] <= (10 * 3 * 1.25) / 60
    assert resultado.horas_min == pytest.approx(tarea.horas_min)
    assert resultado.horas_max == pytest.approx(tarea.horas_max)


def test_en_otras_tareas_minimo_es_igual_al_maximo_y_a_las_horas_normales():
    regla = Regla(10, 8, se_cuenta_por="superficie_m2", tarea="pintura")
    resultado = estimar(
        [(regla, None)],
        0,
        item={"superficie_m2": 5, "proceso_soldadura": "electrodo"},
        parametros=PARAMETROS_RANGO,
    )
    assert resultado.horas_min == pytest.approx(resultado.horas_reglas)
    assert resultado.horas_max == pytest.approx(resultado.horas_reglas)


def test_soldadura_sin_proceso_no_tiene_rango():
    regla = Regla(15, 5, se_cuenta_por="uniones", tarea="soldadura")
    resultado = estimar(
        [(regla, None)],
        0,
        item={"uniones": 40},
        parametros=PARAMETROS_RANGO,
    )
    assert resultado.horas_min == pytest.approx(resultado.horas_reglas)
    assert resultado.horas_max == pytest.approx(resultado.horas_reglas)


def test_mismas_entradas_producen_el_mismo_rango():
    regla = Regla(15, 5, se_cuenta_por="uniones", tarea="soldadura")
    item = {"uniones": 40, "proceso_soldadura": "tig"}
    uno = estimar([(regla, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    otro = estimar([(regla, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    assert (uno.horas_min, uno.horas_max) == (otro.horas_min, otro.horas_max)
    assert uno.horas_por_rol == otro.horas_por_rol


def test_el_margen_no_se_usa_como_rango():
    regla = Regla(15, 5, se_cuenta_por="uniones", tarea="soldadura")
    item = {"uniones": 40, "proceso_soldadura": "electrodo"}
    sin_margen = estimar([(regla, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    con_margen = estimar([(regla, None)], 25, item=item, parametros=PARAMETROS_RANGO)
    assert (sin_margen.horas_min, sin_margen.horas_max) == (
        con_margen.horas_min,
        con_margen.horas_max,
    )
    assert con_margen.horas_sugeridas == pytest.approx(sin_margen.horas_sugeridas * 1.25)


def test_tarea_manual_de_soldadura_da_el_mismo_rango_sola_o_acompanada():
    manual = Regla(15, 5, se_cuenta_por="uniones", tarea="soldadura")
    item = {"uniones": 40, "proceso_soldadura": "electrodo"}
    otra = Regla(
        0,
        8,
        se_cuenta_por="uniones",
        tarea="armado",
        regla_id=2,
        minutos_por_rol={"oficial": 8},
    )

    sola = estimar([(manual, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    acompanada = estimar([(manual, None), (otra, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    manual_acompanada = next(t for t in acompanada.detalle if t.tarea == "soldadura")

    assert sola.detalle[0].horas_min == pytest.approx(manual_acompanada.horas_min)
    assert sola.detalle[0].horas_max == pytest.approx(manual_acompanada.horas_max)
    assert manual_acompanada.horas_por_rol == {}
    assert manual_acompanada.horas_min == pytest.approx(165 / 60)
    assert manual_acompanada.horas_max == pytest.approx(315 / 60)


def test_factores_de_rango_salen_de_los_parametros():
    factores = factores_rango_soldadura("soldadura", "tig", PARAMETROS_RANGO)
    assert (factores.minimo, factores.maximo) == pytest.approx((0.81, 1.3))
    assert factores.clave_min == "rango_min_tig"
    assert factores.clave_max == "rango_max_tig"
    # El proceso solo afecta a soldadura.
    assert factores_rango_soldadura("pintura", "electrodo", PARAMETROS_RANGO).aplica is False


def test_proceso_de_soldadura_tiene_que_ser_exacto():
    assert factores_rango_soldadura("soldadura", "mig|tig", PARAMETROS_RANGO).aplica is False
    assert factores_rango_soldadura("soldadura", "electrodo tig", PARAMETROS_RANGO).aplica is False


@pytest.mark.parametrize(
    ("parametros", "clave"),
    [
        ({}, "rango_min_electrodo"),
        ({"rango_min_electrodo": "0.75"}, "rango_max_electrodo"),
    ],
)
def test_soldadura_con_proceso_valido_exige_los_parametros_de_rango(parametros, clave):
    with pytest.raises(ParametroInvalido) as error:
        factores_rango_soldadura("soldadura", "electrodo", parametros)
    assert error.value.clave == clave
    assert "no existe en la tabla parametro" in str(error.value)


@pytest.mark.parametrize("valor", ["abc", "nan", "inf", "0", "-1"])
def test_factor_de_rango_invalido_avisa_cual_parametro(valor):
    with pytest.raises(ParametroInvalido) as error:
        factores_rango_soldadura(
            "soldadura",
            "electrodo",
            {"rango_min_electrodo": valor, "rango_max_electrodo": "1.5"},
        )
    assert error.value.clave == "rango_min_electrodo"
    assert "rango_min_electrodo" in str(error.value)


def test_factores_de_rango_invertidos_avisan_el_parametro():
    with pytest.raises(ParametroInvalido) as error:
        factores_rango_soldadura(
            "soldadura",
            "mig",
            {"rango_min_mig": "1.5", "rango_max_mig": "0.83"},
        )
    assert error.value.clave == "rango_min_mig"
    assert "rango_min_mig" in str(error.value)


def test_factores_de_rango_tienen_que_rodear_al_normal():
    with pytest.raises(ParametroInvalido) as error:
        factores_rango_soldadura(
            "soldadura",
            "mig",
            {"rango_min_mig": "1.1", "rango_max_mig": "1.2"},
        )
    assert error.value.clave == "rango_min_mig"

    with pytest.raises(ParametroInvalido) as error:
        factores_rango_soldadura(
            "soldadura",
            "mig",
            {"rango_min_mig": "0.8", "rango_max_mig": "0.9"},
        )
    assert error.value.clave == "rango_max_mig"


def test_factor_de_rango_malo_no_afecta_tareas_que_no_son_soldadura():
    factores = factores_rango_soldadura("pintura", "electrodo", {"rango_min_electrodo": "abc"})
    assert (factores.minimo, factores.maximo) == (1.0, 1.0)


def test_horas_con_rango_no_toca_la_preparacion():
    regla = Regla(15, 5)
    rango = horas_con_rango(regla, 10, 0.75, 1.5)
    assert rango.horas == pytest.approx((15 + 10 * 5) / 60)
    assert rango.minimo == pytest.approx((15 + 10 * 5 * 0.75) / 60)
    assert rango.maximo == pytest.approx((15 + 10 * 5 * 1.5) / 60)


def test_tipologia_compleja_ignora_mayusculas_y_tildes():
    from app.domain.estimacion import es_tipologia_compleja

    assert es_tipologia_compleja(None, {"tipo_hoja": " Celosía"})
    assert es_tipologia_compleja("ALERO", {"forma": "Curvo"})
    assert not es_tipologia_compleja("alero", {"forma": "recto"})
    assert not es_tipologia_compleja("reja", {"forma": "curvo"})
    assert not es_tipologia_compleja("reja", {})


# Reglas iniciales ("a validar"): (tarea, T min, min/unidad, se_cuenta_por, condición, ítem, Q)
ET = "proceso_soldadura=electrodo|tig"
REGLAS_INICIALES = [
    ("corte", 10, 3, "n_cortes", None, {"n_cortes": 8}, 8),
    ("soldar", 15, 5, "uniones", ET, {"uniones": 12}, 12),
    ("soldar", 15, 6.5, "uniones", "proceso_soldadura=mig", {"uniones": 10}, 10),
    ("soldar", 15, 12, "metros_soldadura", ET, {"metros_soldadura": 3.5}, 3.5),
    ("soldar", 15, 15.6, "metros_soldadura", "proceso_soldadura=mig", {"metros_soldadura": 2}, 2),
    ("pintura", 10, 8, "superficie_m2", None, {"superficie_m2": 4.5}, 4.5),
    ("colocación de herrajes", 0, 6, "cant_herrajes", None, {"cant_herrajes": 4}, 4),
]  # fmt: skip


@pytest.mark.parametrize("tarea,fijo,por_unidad,cuenta,condicion,datos,q", REGLAS_INICIALES)
def test_regla_inicial_calcula_horas(tarea, fijo, por_unidad, cuenta, condicion, datos, q):
    regla = Regla(fijo, por_unidad, se_cuenta_por=cuenta, condicion=condicion, tarea=tarea)
    proceso = condicion.split("=")[1].split("|")[0] if condicion else None
    item = {"cantidad": 2, "proceso_soldadura": proceso, **datos}
    res = estimar([(regla, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    assert res.detalle[0].cantidad == q
    assert res.horas_reglas == pytest.approx((fijo + q * por_unidad) / 60)


def test_traslado_por_km_de_la_distancia_del_calculo():
    # (10 + 12 km × 5 min) / 60 = 70/60 h
    regla = Regla(10, 5, se_cuenta_por="km", tarea="traslado")
    res = estimar([(regla, None)], 0, item={"cantidad": 1}, distancia_km=12)
    assert res.horas_reglas == pytest.approx(70 / 60)


def test_mismos_datos_mismas_horas():
    regla = Regla(15, 6.5, se_cuenta_por="uniones", condicion="proceso_soldadura=mig")
    item = {"cantidad": 2, "uniones": 7, "proceso_soldadura": "mig"}
    r1 = estimar([(regla, None)], 10, item=item, parametros=PARAMETROS_RANGO)
    r2 = estimar([(regla, None)], 10, item=item, parametros=PARAMETROS_RANGO)
    assert r1 == r2
    assert r1.horas_reglas == pytest.approx((15 + 7 * 6.5) / 60)


def test_sin_reglas_no_calcula_nada():
    res = estimar([], 10, item={"cantidad": 1, "uniones": 5})
    assert res.horas_reglas == 0
    assert res.detalle == []


# ---------------------------------------------------------------------------
# Explicación estructurada y `parcial` (#8)
# ---------------------------------------------------------------------------


def test_tarea_calculada_trae_t_c_q_f_roles_y_condicion():
    regla = Regla(
        30,
        11,
        factor_complejidad=1.5,
        regla_id=3,
        tarea="soldadura",
        se_cuenta_por="uniones",
        condicion="proceso_soldadura=electrodo|tig",
        minutos_por_rol={"oficial": 8, "peon": 3},
    )
    item = {"uniones": 10, "proceso_soldadura": "tig"}
    t = estimar([(regla, None)], 0, item=item, parametros=PARAMETROS_RANGO).detalle[0]
    # Q = 10 uniones. T = 30 va al oficial, el de mayor categoría.
    # oficial: (30 + 10 × 8) × 1,5 = 165 min = 2,75 h; peón: (10 × 3) × 1,5 = 45 min = 0,75 h
    assert (t.tiempo_preparacion_min, t.cantidad, t.minutos_por_unidad) == (30, 10, 11)
    assert t.factor_complejidad == 1.5
    assert t.minutos_por_rol == {"oficial": 8, "peon": 3}
    assert t.rol_preparacion == "oficial"
    assert t.horas_por_rol == pytest.approx({"oficial": 2.75, "peon": 0.75})
    assert t.condicion == "proceso_soldadura=electrodo|tig"
    assert t.condiciones == [
        {
            "campo": "proceso_soldadura",
            "operador": "=",
            "valor_regla": "electrodo|tig",
            "valor_item": "tig",
        }
    ]
    assert "soldadura" in t.explicacion  # el texto de siempre se conserva


def test_regla_que_no_aplica_no_deja_parcial_al_item():
    # Soldadura MIG en un ítem con electrodo: la condición no se cumple, no falta ningún dato.
    # La de electrodo sí aplica: (15 + 10 × 5) = 65 min.
    mig = Regla(15, 4.2, regla_id=3, tarea="soldadura", se_cuenta_por="uniones",
                condicion="proceso_soldadura=mig")  # fmt: skip
    electrodo = Regla(15, 5, regla_id=2, tarea="soldadura", se_cuenta_por="uniones",
                      condicion="proceso_soldadura=electrodo|tig")  # fmt: skip
    item = {**ITEM, "proceso_soldadura": "electrodo"}
    r = estimar([(mig, None), (electrodo, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    assert r.horas_reglas == pytest.approx(65 / 60)
    assert [(o.regla_id, o.tipo) for o in r.no_aplica] == [(3, "condicion_no_cumple")]
    assert r.sin_calcular == []  # ya hay otra regla de la tarea: no hay "sin regla"
    assert r.parcial is False


def test_dato_faltante_para_evaluar_la_condicion_deja_parcial():
    # Sin `proceso_soldadura` no se sabe cuál regla de soldadura corresponde: faltan horas.
    regla = Regla(15, 5, regla_id=2, tarea="soldadura", se_cuenta_por="uniones",
                  condicion="proceso_soldadura=electrodo|tig")  # fmt: skip
    r = estimar([(regla, None)], 0, item=ITEM)
    assert r.detalle == [] and r.no_aplica == []
    assert (r.sin_calcular[0].tipo, r.sin_calcular[0].regla_id) == ("dato_faltante", 2)
    assert "proceso_soldadura" in r.sin_calcular[0].motivo
    assert r.parcial is True


def test_dato_faltante_para_q_deja_parcial_y_no_se_toma_como_cero():
    regla = Regla(10, 3, regla_id=1, tarea="corte", se_cuenta_por="n_cortes")
    r = estimar([(regla, None)], 0, item=ITEM)
    assert r.horas_reglas == 0 and r.detalle == []
    assert r.sin_calcular[0].tipo == "dato_faltante"
    assert "n_cortes" in r.sin_calcular[0].motivo
    assert r.parcial is True


def test_ambiguedad_informa_las_reglas_y_deja_parcial():
    r1 = Regla(0, 1, regla_id=1, tarea="soldadura", se_cuenta_por="uniones",
               condicion="proceso_soldadura=mig")  # fmt: skip
    r2 = Regla(0, 2, regla_id=2, tarea="soldadura", se_cuenta_por="uniones",
               condicion="tipo_trabajo=porton")  # fmt: skip
    item = {**ITEM, "tipo_trabajo": "porton", "proceso_soldadura": "mig"}
    r = estimar([(r1, None), (r2, None)], 0, item=item, parametros=PARAMETROS_RANGO)
    assert r.detalle == []
    assert (r.sin_calcular[0].tipo, r.sin_calcular[0].regla_ids) == ("ambigua", [1, 2])
    assert r.parcial is True


def test_condicion_invalida_deja_parcial():
    regla = Regla(0, 1, regla_id=1, tarea="soldadura", se_cuenta_por="uniones",
                  condicion="ancho_m <> 3")  # fmt: skip
    r = estimar([(regla, None)], 0, item=ITEM)
    assert r.sin_calcular[0].tipo == "condicion_invalida"
    assert r.parcial is True


def test_calculadas_y_sin_regla_conviven_sin_parcial():
    # corte se calcula: (10 + 4 × 3) = 22 min. Pintura exige tipo_trabajo=porton y es una reja.
    corte = Regla(10, 3, regla_id=1, tarea="corte", se_cuenta_por="n_cortes")
    pintura = Regla(10, 8, regla_id=6, tarea="pintura", se_cuenta_por="superficie_m2",
                    condicion="tipo_trabajo=porton")  # fmt: skip
    item = {"n_cortes": 4, "superficie_m2": 6, "tipo_trabajo": "reja"}
    r = estimar([(corte, None), (pintura, None)], 0, item=item)
    assert [t.tarea for t in r.detalle] == ["corte"]
    assert r.horas_reglas == pytest.approx(22 / 60)
    assert [(o.tarea, o.tipo) for o in r.sin_calcular] == [("pintura", "sin_regla")]
    assert [o.regla_id for o in r.no_aplica] == [6]
    assert r.parcial is False


def test_total_por_rol_con_estimacion_parcial_suma_solo_lo_calculado():
    # corte (oficial): (10 + 4 × 3) = 22 min → 0,3667 h. Pulido (medio oficial) sin `uniones`:
    # no se calcula y no se reemplaza por 0. Total por rol: solo oficial; no aparece medio_oficial.
    corte = Regla(10, 3, regla_id=1, tarea="corte", se_cuenta_por="n_cortes",
                  minutos_por_rol={"oficial": 3})  # fmt: skip
    pulido = Regla(5, 3, regla_id=9, tarea="pulido", se_cuenta_por="uniones",
                   minutos_por_rol={"medio_oficial": 3})  # fmt: skip
    r = estimar([(corte, None), (pulido, None)], 0, item={"n_cortes": 4})
    assert r.parcial is True
    assert r.horas_por_rol == pytest.approx({"oficial": 22 / 60})
    assert r.horas_reglas == pytest.approx(22 / 60)
    assert r.sin_calcular[0].tarea == "pulido"


def test_calculo_parcial_totales_por_rol_solo_con_lo_calculado():
    corte = Regla(10, 3, regla_id=1, tarea="corte", se_cuenta_por="n_cortes",
                  minutos_por_rol={"oficial": 3})  # fmt: skip
    pulido = Regla(5, 3, regla_id=9, tarea="pulido", se_cuenta_por="uniones",
                   minutos_por_rol={"medio_oficial": 3})  # fmt: skip
    completo = ItemAEstimar("a", {"n_cortes": 4, "uniones": 10}, [(corte, None), (pulido, None)])
    incompleto = ItemAEstimar("b", {"n_cortes": 4}, [(corte, None), (pulido, None)])
    r = estimar_calculo([completo, incompleto])
    # a: oficial 22 min + medio oficial (5 + 10 × 3) = 35 min. b: solo oficial 22 min.
    assert [i.parcial for i in r.items] == [False, True]
    assert r.parcial is True
    assert r.horas_por_rol == pytest.approx({"oficial": 44 / 60, "medio_oficial": 35 / 60})


# ---------------------------------------------------------------------------
# Factor de complejidad F (#7): los valores salen de `parametro`, no del código
# ---------------------------------------------------------------------------

PARAMETROS_F = {
    "factor_complejidad_sencillo": "0.85",
    "factor_complejidad_intermedio": "1.0",
    "factor_complejidad_complejo": "1.3",
}


@pytest.mark.parametrize(
    ("complejidad", "f", "minutos"),
    [
        # Soldadura por electrodo, 10 uniones: (15 + 10 × 5) = 65 min antes de F
        ("sencillo", 0.85, 55.25),  # 65 × 0,85
        ("intermedio", 1.0, 65.0),  # 65 × 1
        ("complejo", 1.3, 84.5),  # 65 × 1,3
    ],
)
def test_cada_complejidad_usa_su_factor_de_parametro(complejidad, f, minutos):
    factor = LectorReglasDb.obtener_factor_complejidad(PARAMETROS_F, complejidad)
    assert factor == f
    regla = Regla(15, 5, factor_complejidad=factor, tarea="soldadura", se_cuenta_por="uniones",
                  minutos_por_rol={"oficial": 5})  # fmt: skip
    r = estimar([(regla, None)], 0, item=ITEM)
    assert r.detalle[0].factor_complejidad == f
    assert r.horas_por_rol == pytest.approx({"oficial": minutos / 60})


def test_el_factor_viene_de_la_tabla_y_no_de_una_constante():
    # Si Delmonte cambia el valor en `parametro`, cambia el cálculo sin tocar el código.
    otros = {**PARAMETROS_F, "factor_complejidad_complejo": "1.5"}
    assert LectorReglasDb.obtener_factor_complejidad(otros, "complejo") == 1.5


# ---------------------------------------------------------------------------
# Reglas iniciales de Delmonte (#13), tal como las siembra el backend en
# alembic/versions (20261208_01_reglas_tiempo, a5d20c7e8f14, b81f4d2a6c37).
# Son valores de ejemplo, todos "a validar" con Delmonte: no son mediciones.
# ---------------------------------------------------------------------------

# id: (tarea, rubro, se_cuenta_por, condicion, T, min_oficial, min_medio_oficial, min_peon, activa)
ELECTRODO_TIG = "proceso_soldadura=electrodo|tig"
SEMILLA = {
    1: ("corte", "taller", "n_cortes", None, 10, 3, 0, 0, True),
    2: ("soldadura", "taller", "uniones", ELECTRODO_TIG, 15, 5, 0, 0, True),
    3: ("soldadura", "taller", "uniones", "proceso_soldadura=mig", 15, 4.2, 0, 0, True),
    4: ("soldadura", "taller", "metros_soldadura", ELECTRODO_TIG, 15, 11, 0, 0, False),
    5: ("soldadura", "taller", "metros_soldadura", "proceso_soldadura=mig", 15, 6, 0, 0, False),
    6: ("pintura", "pintura", "superficie_m2", None, 10, 0, 8, 0, True),
    7: ("traslado", "traslado", "km", None, 10, 0, 0, 5, True),
    8: ("herrajes", "taller", "cant_herrajes", None, 0, 6, 0, 0, True),
    9: ("pulido", "taller", "uniones", None, 5, 0, 3, 0, True),
}  # fmt: skip


def regla_inicial(regla_id: int, factor: float = 1.0) -> Regla:
    tarea, rubro, cuenta, condicion, t, of, mo, pe, activa = SEMILLA[regla_id]
    return Regla(
        t,
        of + mo + pe,
        factor,
        regla_id=regla_id,
        se_cuenta_por=cuenta,
        condicion=condicion,
        tarea=tarea,
        activa=activa,
        minutos_por_rol={"oficial": of, "medio_oficial": mo, "peon": pe},
        rubro=rubro,
    )


def estimar_inicial(ids, item, distancia_km=None):
    tareas = [(regla_inicial(i), None) for i in ids]
    return estimar(tareas, 0, item=item, distancia_km=distancia_km, parametros=PARAMETROS_RANGO)


def test_regla_1_corte_por_n_cortes():
    # Q = 12 cortes; T = 10 va al oficial (único rol con minutos); C oficial = 3
    # (10 + 12 × 3) = 46 min = 0,7667 h
    r = estimar_inicial([1], {"n_cortes": 12})
    assert r.detalle[0].cantidad == 12
    assert r.detalle[0].rol_preparacion == "oficial"
    assert r.horas_por_rol == pytest.approx({"oficial": 46 / 60})


@pytest.mark.parametrize("proceso", ["electrodo", "tig"])
def test_regla_2_soldadura_electrodo_o_tig_por_uniones(proceso):
    # Condición proceso_soldadura=electrodo|tig se cumple. Q = 10 uniones, T = 15, C oficial = 5
    # (15 + 10 × 5) = 65 min = 1,0833 h; la regla 3 (mig) no aplica
    r = estimar_inicial([2, 3], {"uniones": 10, "proceso_soldadura": proceso})
    assert [t.regla_id for t in r.detalle] == [2]
    assert [o.regla_id for o in r.no_aplica] == [3]
    assert r.detalle[0].condiciones[0]["valor_item"] == proceso
    assert r.horas_por_rol == pytest.approx({"oficial": 65 / 60})
    assert r.parcial is False


def test_regla_3_soldadura_mig_por_uniones():
    # Condición proceso_soldadura=mig se cumple. Q = 10, T = 15, C oficial = 4,2
    # (15 + 10 × 4,2) = 57 min = 0,95 h; la regla 2 (electrodo|tig) no aplica
    r = estimar_inicial([2, 3], {"uniones": 10, "proceso_soldadura": "mig"})
    assert [t.regla_id for t in r.detalle] == [3]
    assert [o.regla_id for o in r.no_aplica] == [2]
    assert r.horas_por_rol == pytest.approx({"oficial": 57 / 60})
    assert r.parcial is False


def test_reglas_4_y_5_soldadura_por_metros_arrancan_inactivas():
    # Inactivas para no sumar dos veces lo mismo que las de uniones: no calculan nada.
    # Solo cuentan las reglas 2 y 3: (15 + 10 × 5) = 65 min = 1,0833 h
    item = {"uniones": 10, "metros_soldadura": 4, "proceso_soldadura": "electrodo"}
    r = estimar_inicial([2, 3, 4, 5], item)
    assert [t.regla_id for t in r.detalle] == [2]
    assert {(o.regla_id, o.tipo) for o in r.no_aplica} == {
        (3, "condicion_no_cumple"),
        (4, "inactiva"),
        (5, "inactiva"),
    }
    assert r.horas_reglas == pytest.approx(65 / 60)


def test_regla_6_pintura_por_superficie_va_al_medio_oficial():
    # Q = ancho 2 m × alto 1,5 m × 2 unidades = 6 m². T = 10 va al medio oficial (el único rol)
    # C medio oficial = 8: (10 + 6 × 8) = 58 min = 0,9667 h
    r = estimar_inicial([6], {"cantidad": 2, "ancho_m": 2, "alto_m": 1.5})
    assert r.detalle[0].cantidad == 6
    assert r.detalle[0].rol_preparacion == "medio_oficial"
    assert r.horas_por_rol == pytest.approx({"medio_oficial": 58 / 60})


def test_regla_7_traslado_por_km_va_al_peon():
    # Q = 20 km. T = 10 va al peón (único rol); C peón = 5: (10 + 20 × 5) = 110 min = 1,8333 h
    r = estimar_inicial([7], {}, distancia_km=20)
    assert r.detalle[0].cantidad == 20
    assert r.horas_por_rol == pytest.approx({"peon": 110 / 60})


def test_regla_8_herrajes_sin_preparacion():
    # Q = 4 herrajes, T = 0 (no hay preparación), C oficial = 6: 4 × 6 = 24 min = 0,4 h
    r = estimar_inicial([8], {"cant_herrajes": 4})
    assert r.detalle[0].rol_preparacion is None
    assert r.horas_por_rol == pytest.approx({"oficial": 24 / 60})


def test_regla_9_pulido_cuenta_las_uniones_con_el_medio_oficial():
    # Q = 10 uniones (lo mismo que se suelda). T = 5 al medio oficial, C = 3
    # (5 + 10 × 3) = 35 min = 0,5833 h
    r = estimar_inicial([9], {"uniones": 10})
    assert r.horas_por_rol == pytest.approx({"medio_oficial": 35 / 60})


def test_reglas_iniciales_con_los_tres_roles_y_factor_complejo():
    # Portón MIG complejo (F = 1,3), 2 unidades de 2 × 1,5 m, 12 cortes, 10 uniones, 4 herrajes,
    # traslado de 20 km. Minutos antes de F:
    #   oficial: corte 46 + soldadura MIG 57 + herrajes 24 = 127 min
    #   medio oficial: pintura 58 + pulido 35 = 93 min
    #   peón: traslado 110 min
    # Con F = 1,3: oficial 165,1 min = 2,7517 h; medio oficial 120,9 min = 2,015 h;
    # peón 143 min = 2,3833 h. Total 429 min = 7,15 h (330 min × 1,3).
    item = {
        "tipo_trabajo": "porton",
        "cantidad": 2,
        "ancho_m": 2,
        "alto_m": 1.5,
        "n_cortes": 12,
        "uniones": 10,
        "proceso_soldadura": "mig",
        "cant_herrajes": 4,
    }
    ids = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    tareas = [(regla_inicial(i, factor=1.3), None) for i in ids]
    r = estimar(tareas, 0, item=item, distancia_km=20, parametros=PARAMETROS_RANGO)
    assert r.horas_por_rol == pytest.approx(
        {"oficial": 165.1 / 60, "medio_oficial": 120.9 / 60, "peon": 143 / 60}
    )
    assert r.horas_reglas == pytest.approx(429 / 60)
    assert r.parcial is False
    # Los mismos datos de entrada dan siempre las mismas horas.
    otra = estimar(tareas, 0, item=item, distancia_km=20, parametros=PARAMETROS_RANGO)
    assert otra.horas_por_rol == r.horas_por_rol


def test_traslado_con_varios_items_se_cuenta_una_sola_vez_y_se_reparte():
    # Regla 7 con 20 km: 110 min de peón = 1,8333 h, una vez para toda la obra.
    # Se reparte entre los 2 ítems con colocación: 55 min = 0,9167 h cada uno; el de sin
    # colocación no recibe. Cada ítem además calcula su corte: (10 + 4 × 3) = 22 min.
    corte = (regla_inicial(1), None)
    traslado = (regla_inicial(7), None)
    items = [
        ItemAEstimar("a", {"n_cortes": 4, "lleva_colocacion": True}, [corte, traslado]),
        ItemAEstimar("b", {"n_cortes": 4, "lleva_colocacion": True}, [corte, traslado]),
        ItemAEstimar("c", {"n_cortes": 4, "lleva_colocacion": False}, [corte, traslado]),
    ]
    r = estimar_calculo(items, distancia_km=20)
    assert r.calculo.horas_reglas == pytest.approx(110 / 60)
    assert [i.traslado_asignado.horas for i in r.items] == pytest.approx([55 / 60, 55 / 60, 0])
    # Total: 3 cortes de 22 min + el traslado una vez = 66 + 110 = 176 min
    assert r.horas_reglas == pytest.approx(176 / 60)
    assert r.horas_por_rol == pytest.approx({"oficial": 66 / 60, "peon": 110 / 60})
    assert r.parcial is False
