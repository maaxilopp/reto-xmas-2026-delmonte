"""Tests del algoritmo k-NN (capa domain). Correr desde la raíz del repo:  python -m pytest"""

import unittest

from app.domain.knn import Config, distancia, estimar_factor
from app.evaluacion.evaluar import evaluar_loo
from app.evaluacion.sinteticos import generar_historial


def item(id_, tipo="porton", peso=100.0, uniones=16, **extra):
    base = {
        "id": id_,
        "tipo_trabajo": tipo,
        "peso_kg": peso,
        "uniones": uniones,
        "ancho_m": 3.0,
        "alto_m": 2.0,
    }
    base.update(extra)
    return base


def entrada(id_, reales, reglas, **kw):
    flags = {k: kw.pop(k) for k in ("registro_completo", "es_medido") if k in kw}
    return {"item": item(id_, **kw), "horas_reales": reales, "horas_reglas": reglas, **flags}


class TestActivacion(unittest.TestCase):
    def test_menos_de_3_comparables_no_corrige(self):
        r = estimar_factor(item(99), [entrada(1, 30, 26), entrada(2, 31, 26)])
        self.assertFalse(r["usa_knn"])
        self.assertEqual(r["factor_analogia"], 1.0)
        self.assertEqual(r["confianza"], "baja")
        self.assertEqual(r["referencias"], [])
        self.assertEqual(r["comparables"], 2)

    def test_historial_vacio(self):
        r = estimar_factor(item(99), [])
        self.assertFalse(r["usa_knn"])

    def test_con_3_comparables_corrige(self):
        r = estimar_factor(item(99), [entrada(i, 30, 26) for i in (1, 2, 3)])
        self.assertTrue(r["usa_knn"])

    def test_sin_tipo_trabajo_falla(self):
        with self.assertRaises(ValueError):
            estimar_factor({"id": 1}, [])


class TestFactor(unittest.TestCase):
    def test_ejemplo_de_backend_25_sobre_23(self):
        hist = [entrada(i, 25, 23) for i in (1, 2, 3)]
        r = estimar_factor(item(99), hist)
        self.assertAlmostEqual(r["factor_analogia"], 25 / 23, places=3)

    def test_mediana_ignora_un_dato_raro(self):
        hist = [entrada(1, 11, 10), entrada(2, 11, 10), entrada(3, 50, 10)]
        r = estimar_factor(item(99), hist)
        self.assertAlmostEqual(r["factor_analogia"], 1.1, places=3)
        self.assertEqual(r["factor_max"], 2.0)  # el extremo queda acotado

    def test_topes(self):
        alto = estimar_factor(item(99), [entrada(i, 90, 10) for i in (1, 2, 3)])
        bajo = estimar_factor(item(99), [entrada(i, 1, 10) for i in (1, 2, 3)])
        self.assertEqual(alto["factor_analogia"], 2.0)
        self.assertEqual(bajo["factor_analogia"], 0.5)

    def test_rango_min_max(self):
        hist = [entrada(1, 9, 10), entrada(2, 11, 10), entrada(3, 13, 10)]
        r = estimar_factor(item(99), hist)
        self.assertEqual((r["factor_min"], r["factor_max"]), (0.9, 1.3))


class TestFiltros(unittest.TestCase):
    def setUp(self):
        self.buenos = [entrada(i, 30, 26) for i in (1, 2, 3)]

    def test_solo_mismo_tipo_de_trabajo(self):
        r = estimar_factor(item(99), self.buenos + [entrada(4, 99, 10, tipo="escalera")])
        self.assertEqual(r["comparables"], 3)
        self.assertNotIn(4, [x["item_historico_id"] for x in r["referencias"]])

    def test_un_item_no_es_vecino_de_si_mismo(self):
        r = estimar_factor(item(1), self.buenos)
        self.assertEqual(r["comparables"], 2)
        self.assertFalse(r["usa_knn"])

    def test_descarta_registro_incompleto(self):
        r = estimar_factor(item(99), self.buenos + [entrada(4, 5, 26, registro_completo=False)])
        self.assertEqual(r["comparables"], 3)

    def test_descarta_horas_no_medidas(self):
        r = estimar_factor(item(99), self.buenos + [entrada(4, 5, 26, es_medido=False)])
        self.assertEqual(r["comparables"], 3)

    def test_descarta_horas_invalidas(self):
        malos = [entrada(4, 30, 0), entrada(5, 0, 26), entrada(6, -3, 26)]
        r = estimar_factor(item(99), self.buenos + malos)
        self.assertEqual(r["comparables"], 3)  # no hay división por cero


class TestDistancia(unittest.TestCase):
    cfg = Config()

    def test_items_iguales_distancia_cero(self):
        d, cob = distancia(item(1), item(2), self.cfg)
        self.assertEqual(d, 0.0)
        self.assertEqual(cob, 1.0)

    def test_valores_faltantes_se_ignoran(self):
        a = item(1, metros_soldadura=24.0)
        b = item(2)  # no tiene metros_soldadura
        d, cob = distancia(a, b, self.cfg)
        self.assertEqual(d, 0.0)
        self.assertLess(cob, 1.0)

    def test_categorica_distinta_suma_distancia(self):
        a = item(1, caracteristicas={"movimiento": "batiente"})
        b = item(2, caracteristicas={"movimiento": "corredizo"})
        d, _ = distancia(a, b, self.cfg)
        self.assertGreater(d, 0.0)

    def test_poca_cobertura_no_es_comparable(self):
        nuevo = item(
            99,
            metros_soldadura=20.0,
            n_cortes=40,
            cant_herrajes=3,
            complejidad=2,
            terminacion="pintura",
        )
        pobre = {"id": 1, "tipo_trabajo": "porton", "peso_kg": 100.0}
        hist = [
            {"item": {**pobre, "id": i}, "horas_reales": 30, "horas_reglas": 26} for i in (1, 2, 3)
        ]
        r = estimar_factor(nuevo, hist)
        self.assertEqual(r["comparables"], 0)


class TestVecinos(unittest.TestCase):
    def test_orden_por_cercania_y_k(self):
        hist = [
            entrada(1, 30, 26, peso=300),
            entrada(2, 30, 26, peso=102),
            entrada(3, 30, 26, peso=100),
            entrada(4, 30, 26, peso=140),
        ]
        r = estimar_factor(item(99, peso=100), hist)
        self.assertEqual([x["item_historico_id"] for x in r["referencias"]], [3, 2, 4])
        sims = [x["similitud"] for x in r["referencias"]]
        self.assertEqual(sims, sorted(sims, reverse=True))
        self.assertEqual(r["comparables"], 4)

    def test_resultado_reproducible(self):
        hist = [entrada(i, 30 + i, 26) for i in range(1, 8)]
        self.assertEqual(estimar_factor(item(99), hist), estimar_factor(item(99), hist))

    def test_distancia_maxima(self):
        hist = [entrada(i, 30, 26, peso=1000) for i in (1, 2, 3)]
        r = estimar_factor(item(99, peso=100), hist, Config(distancia_maxima=0.2))
        self.assertFalse(r["usa_knn"])


class TestConfianza(unittest.TestCase):
    def test_vecinos_parecidos_y_consistentes_dan_confianza_alta(self):
        hist = [entrada(i, 30, 26) for i in range(1, 7)]
        self.assertEqual(estimar_factor(item(99), hist)["confianza"], "alta")

    def test_vecinos_dispares_bajan_la_confianza(self):
        hist = [entrada(1, 20, 26), entrada(2, 30, 26), entrada(3, 45, 26)]
        self.assertEqual(estimar_factor(item(99), hist)["confianza"], "baja")


class TestSinteticoYEvaluacion(unittest.TestCase):
    def test_el_knn_mejora_el_error_en_datos_con_sesgo(self):
        res = evaluar_loo(generar_historial())
        self.assertGreater(res["total"]["n_con_knn"], 0)
        self.assertLess(res["total"]["error_item"], res["total"]["error_reglas"])

    def test_generador_marca_los_datos_como_ficticios(self):
        self.assertTrue(all(e["ficticio"] for e in generar_historial({"porton": 5, "escalera": 5})))


if __name__ == "__main__":
    unittest.main()
