import importlib.util
import math
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.valores import FAMILIA_MATERIAL

RUTA = next(Path("alembic/versions").glob("*_seed_catalogo_de_materiales.py"))
_spec = importlib.util.spec_from_file_location("seed_materiales", RUTA)
_migracion = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_migracion)
MATERIALES = _migracion.MATERIALES


def test_cada_material_tiene_los_seis_campos_sin_precios():
    # nombre, familia, subfamilia, unidad, peso_kg_m, hueco: ni precio ni costo (decisión D7)
    assert all(len(m) == 6 for m in MATERIALES)


def test_familias_validas():
    assert {m[1] for m in MATERIALES} <= set(FAMILIA_MATERIAL)


def test_nombres_unicos():
    nombres = [m[0] for m in MATERIALES]
    assert len(nombres) == len(set(nombres))


def test_perfiles_tienen_peso_positivo_y_herrajes_no_lo_necesitan():
    for nombre, familia, _sub, _unidad, peso, _hueco in MATERIALES:
        if familia == "perfil":
            assert Decimal(peso) > 0, nombre
        else:
            assert peso is None, nombre


def test_peso_de_los_redondos_coincide_con_la_geometria():
    # Ø10 mm: π · 10² / 4 = 78,54 mm² · 7,85 g/cm³ = 0,6165 kg/m (el Excel dice 0,6194: +0,5 %).
    # Un peso que se aleje más de 3,5 % del teórico es un error de carga (en el Excel del cliente
    # los "Cuadrados" traían pesos de redondo y por eso no se cargaron).
    redondos = [m for m in MATERIALES if m[0].startswith("Redondo Ø")]
    assert len(redondos) == 9
    for nombre, _f, _s, _u, peso, _h in redondos:
        diametro = int(re.search(r"Ø(\d+)", nombre).group(1))
        teorico = math.pi * diametro**2 / 4 * 7.85 / 1000
        assert float(peso) == pytest.approx(teorico, rel=0.035), nombre


def test_catalogo_generico_es_valido_y_no_pisa_la_semilla():
    ruta = next(Path("alembic/versions").glob("*_catalogo_generico_de_herreria.py"))
    spec = importlib.util.spec_from_file_location("catalogo_generico", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    nombres = [m[0] for m in mod.MATERIALES]
    assert len(nombres) == len(set(nombres))
    assert not set(nombres) & {m[0] for m in MATERIALES}
    assert {m[1] for m in mod.MATERIALES} <= set(FAMILIA_MATERIAL)
    assert {m[3] for m in mod.MATERIALES} <= {"barra", "unidad", "m²", "kg"}
    assert {m[2] for m in mod.MATERIALES if m[1] == "herraje"} == {
        "movimiento",
        "cierre",
        "maniobra",
    }
    assert all(len(n) <= 120 for n in nombres)


# --- Perfiles del Excel con kg/m (#11): van después del catálogo genérico ---


def _cargar(glob: str):
    ruta = next(Path("alembic/versions").glob(glob))
    spec = importlib.util.spec_from_file_location(ruta.stem, ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_perfiles = _cargar("*_perfiles_del_excel_con_kg_m.py")
PERFILES = _perfiles.MATERIALES
ACERO = 7.85  # g/cm³


def _pulgadas_a_mm(texto: str) -> float:
    # '1 1/4' → 31,75 mm
    total = 0.0
    for parte in texto.split():
        num, _, den = parte.partition("/")
        total += int(num) / int(den) if den else int(num)
    return total * 25.4


def _por_prefijo(prefijo: str) -> list[tuple]:
    return [m for m in PERFILES if m[0].startswith(prefijo)]


def test_perfiles_tienen_siete_campos_sin_precios():
    # nombre, familia, subfamilia, unidad, peso_kg_m, largo_barra_m, hueco (decisión D7)
    assert all(len(m) == 7 for m in PERFILES)


def test_nombres_unicos_entre_las_tres_migraciones():
    generico = _cargar("*_catalogo_generico_de_herreria.py")
    nombres = [m[0] for m in (*MATERIALES, *generico.MATERIALES, *generico.PERFILES, *PERFILES)]
    assert len(nombres) == len(set(nombres))


def test_todos_son_perfiles_en_barra_con_peso_y_largo():
    for nombre, familia, _sub, unidad, peso, largo, _hueco in PERFILES:
        assert (familia, unidad) == ("perfil", "barra"), nombre
        assert Decimal(peso) > 0, nombre
        assert Decimal(largo) in (Decimal("6"), Decimal("3")), nombre


def test_hueco_solo_en_los_tubulares():
    for nombre, *_, hueco in PERFILES:
        assert hueco is nombre.startswith("Tubular"), nombre


def test_herrajes_de_maniobra_existen_en_la_semilla_sin_subfamilia():
    herrajes = {m[0] for m in MATERIALES if m[1] == "herraje" and m[2] is None}
    assert set(_perfiles.HERRAJES_DE_MANIOBRA) == herrajes


def test_peso_de_los_cuadrados_coincide_con_la_geometria():
    # □16 mm: 16² = 256 mm² · 7,85 = 2,01 kg/m (el Excel decía 1,55, que es el de un Ø16)
    cuadrados = _por_prefijo("Cuadrado ")
    assert len(cuadrados) == 2
    for nombre, *_, peso, _largo, _hueco in cuadrados:
        lado = int(re.search(r"(\d+) mm", nombre).group(1))
        assert float(peso) == pytest.approx(lado**2 * ACERO / 1000, rel=0.01), nombre


def test_peso_de_las_planchuelas_coincide_con_la_geometria():
    # 1" x 1/8": 25,4 · 3,175 = 80,6 mm² · 7,85 = 0,633 kg/m (el Excel dice 0,64: +1,1 %).
    # Se acepta el peso del Excel hasta ±6 % (tablas comerciales); si no, va el teórico.
    planchuelas = _por_prefijo("Planchuela ")
    assert len(planchuelas) == 28
    for nombre, *_, peso, _largo, _hueco in planchuelas:
        ancho, espesor = re.match(r'Planchuela (.+)" x (.+)"', nombre).groups()
        teorico = _pulgadas_a_mm(ancho) * _pulgadas_a_mm(espesor) * ACERO / 1000
        assert float(peso) == pytest.approx(teorico, rel=0.06), nombre


def test_peso_de_los_tubulares_rectangulares_coincide_con_la_geometria():
    # □40x40x1,6: (2·(40 + 40) − 4·1,6) · 1,6 = 245,8 mm² · 7,85 = 1,93 kg/m
    tubulares = [m for m in _por_prefijo("Tubular ") if "redondo" not in m[0]]
    assert len(tubulares) == 22
    for nombre, *_, peso, _largo, _hueco in tubulares:
        a, b, e = map(float, re.match(r"Tubular (\d+)x(\d+) x ([\d.]+) mm", nombre).groups())
        teorico = (2 * (a + b) - 4 * e) * e * ACERO / 1000
        assert float(peso) == pytest.approx(teorico, rel=0.01), nombre


def test_peso_de_los_tubulares_redondos_coincide_con_la_geometria():
    # Ø1" x 1,6: π · (25,4 − 1,6) · 1,6 = 119,6 mm² · 7,85 = 0,94 kg/m
    tubulares = _por_prefijo("Tubular redondo ")
    assert len(tubulares) == 14
    for nombre, *_, peso, _largo, _hueco in tubulares:
        diametro, e = re.match(r'Tubular redondo Ø(.+)" x ([\d.]+) mm', nombre).groups()
        d, e = _pulgadas_a_mm(diametro), float(e)
        teorico = math.pi * (d - e) * e * ACERO / 1000
        assert float(peso) == pytest.approx(teorico, rel=0.01), nombre


def test_pesos_con_dos_decimales_como_la_columna():
    # material.peso_kg_m es NUMERIC(10,2)
    for nombre, *_, peso, _largo, _hueco in PERFILES:
        assert Decimal(peso) == Decimal(peso).quantize(Decimal("0.01")), nombre


def test_perfiles_genericos_con_peso_y_sin_duplicados():
    ruta = next(Path("alembic/versions").glob("*_catalogo_generico_de_herreria.py"))
    spec = importlib.util.spec_from_file_location("catalogo_generico2", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    nombres = [p[0] for p in mod.PERFILES]
    assert len(nombres) == len(set(nombres)) == 52
    assert not set(nombres) & ({m[0] for m in MATERIALES} | {m[0] for m in mod.MATERIALES})
    assert all(Decimal(p[1]) > 0 for p in mod.PERFILES)
    # Cuadrado 40x40 e=2: 4·2·38 = 304 mm² → 2,39 kg/m
    assert dict((p[0], p[1]) for p in mod.PERFILES)["Caño cuadrado 40x40 e=2 mm"] == "2.39"
    assert all(p[2] is False for p in mod.PERFILES if "macizo" in p[0])
