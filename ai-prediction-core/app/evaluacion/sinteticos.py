"""Historial FICTICIO para probar el k-NN y armar la demo antes de tener datos reales.

Todo lo que sale de acá lleva `"ficticio": True`. NO sirve para medir el error real.

Cómo está armado
----------------
* Los campos y valores son los del contrato (`modelos.py` de delmonte_ia): mismos nombres,
  mismas opciones cerradas (ej. terminacion = antioxido_esmalte, galvanizado_afuera...).
* Las "reglas" son una versión gruesa por tamaño, con tasas parecidas a las del cuaderno
  (ej. portón ≈ 3 h + 3 h/m², reguera ≈ 1,15 h/m). Aplican la curva de aprendizaje y el
  factor de complejidad, como las reglas de verdad.
* Las horas "reales" se arman TAREA POR TAREA: las de las reglas multiplicadas por un
  SESGO que depende de lo que las reglas no miran y que pega en tareas distintas (TIG en
  soldadura y pulido, altura en colocación, galvanizado afuera en pintura, movimiento
  basculante en armado y colocación...) y por un ruido de ±7 %. Sin un sesgo, el k-NN no
  tendría nada que corregir.
* Un 60 % de las obras trae las horas por tarea; el resto, solo el total.
* Para parecerse a los datos reales: hay campos opcionales vacíos (metros_soldadura,
  n_cortes...), algunas obras con registro incompleto o con horas no medidas, y tipos
  con muy pocos ítems (para ver el caso "sin k-NN").

Uso:
    from app.evaluacion.sinteticos import generar_historial
    historial = generar_historial()                       # cantidades por defecto
    historial = generar_historial({"porton": 10, "escalera": 5}, semilla=7)
    python -m app.evaluacion.sinteticos          # guarda datos/historial_ficticio.json
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

CANTIDADES_POR_DEFECTO: dict[str, int] = {
    "porton": 40,
    "puerta": 30,
    "reja": 30,
    "baranda": 25,
    "escalera": 20,
    "alero": 8,
    "columna": 6,
    "pergola": 5,
    "mesa": 5,
    "parrilla": 4,
    "reguera": 4,
    "frente_parrillero": 3,
    "chimenea": 3,
    "rejilla": 3,
    "banco": 2,
}

CURVA = 0.848  # 90 %: cantidad ** (1 + log2(0.9))
COMPLEJIDAD_REGLAS = {1: 0.85, 2: 1.00, 3: 1.30}  # lo que aplican las reglas
COMPLEJIDAD_REAL = {1: 0.85, 2: 1.00, 3: 1.40}  # lo que pasa de verdad


def _elegir(rng: random.Random, opciones: dict[Any, float]) -> Any:
    return rng.choices(list(opciones), weights=list(opciones.values()))[0]


def _u(rng: random.Random, a: float, b: float, dec: int = 2) -> float:
    return round(rng.uniform(a, b), dec)


def _talvez(rng: random.Random, valor: Any, prob_vacio: float) -> Any:
    """Deja el campo vacío con cierta probabilidad, como en las obras viejas."""
    return None if rng.random() < prob_vacio else valor


# --------------------------------------------------------------------------- #
# Un generador por tipo: devuelve (campos del ítem, horas de reglas por unidad, sesgo)
# --------------------------------------------------------------------------- #
def _porton(rng):
    ancho, alto = _u(rng, 2.0, 6.0), _u(rng, 1.6, 2.4)
    mov = _elegir(rng, {"batiente": 4, "corredizo": 4, "basculante": 2})
    hoja = _elegir(rng, {"reja": 5, "ciega": 3, "celosia": 1, "francesa": 1})
    car = {
        "movimiento": mov,
        "tipo_hoja": hoja,
        "cantidad_hojas": 1 if mov == "basculante" or ancho < 3.5 else 2,
        "puerta_peatonal": rng.random() < 0.2,
        "automatizacion_por_herreria": rng.random() < 0.15,
    }
    if hoja == "ciega":
        car["chapa_doble"] = rng.random() < 0.4
    m2 = ancho * alto
    sesgo = (
        {"batiente": 1.0, "corredizo": 1.08, "basculante": 1.25}[mov]
        * {"reja": 1.0, "ciega": 1.05, "celosia": 1.12, "francesa": 1.18}[hoja]
        * (1.08 if car.get("chapa_doble") else 1.0)
        * (1.10 if car["puerta_peatonal"] else 1.0)
    )
    return {"ancho_m": ancho, "alto_m": alto, "caracteristicas": car}, m2, 3 + 3.0 * m2, sesgo, 24


def _puerta(rng):
    ancho, alto = _u(rng, 0.8, 1.8), _u(rng, 2.0, 2.4)
    hoja = _elegir(rng, {"reja": 4, "ciega": 4, "celosia": 1, "francesa": 1})
    car = {
        "tipo_hoja": hoja,
        "cantidad_hojas": 1 if ancho < 1.2 else 2,
        "movimiento": _elegir(rng, {"batiente": 85, "corrediza": 15}),
        "pano_fijo": rng.random() < 0.2,
    }
    if hoja == "ciega":
        car["chapa_doble"] = rng.random() < 0.5
    m2 = ancho * alto
    herrajes = rng.randint(1, 3)
    sesgo = (
        {"reja": 1.0, "ciega": 1.04, "celosia": 1.15, "francesa": 1.20}[hoja]
        * (1.10 if car.get("chapa_doble") else 1.0)
        * (1.06 if car["pano_fijo"] else 1.0)
        * (1.05 if car["cantidad_hojas"] == 2 else 1.0)
    )
    extra = {"ancho_m": ancho, "alto_m": alto, "cant_herrajes": herrajes, "caracteristicas": car}
    return extra, m2, 2 + 4.5 * m2 + 0.6 * herrajes, sesgo, 22


def _reja(rng):
    ancho, alto = _u(rng, 1.0, 4.0), _u(rng, 1.0, 2.2)
    diseno = _elegir(rng, {"verticales": 5, "horizontales": 2, "cuadricula": 2, "con_diseno": 1})
    car = {
        "diseno": diseno,
        "separacion_cm": _u(rng, 10, 14, 1),
        "fijacion": _elegir(rng, {"amurada": 4, "atornillada": 3, "soldada": 2}),
    }
    sesgo = (
        {"verticales": 1.0, "horizontales": 0.95, "cuadricula": 1.12, "con_diseno": 1.30}[diseno]
        * (1.06 if car["separacion_cm"] < 11 else 1.0)
        * (1.06 if car["fijacion"] == "amurada" else 1.0)
    )
    m2 = ancho * alto
    return {"ancho_m": ancho, "alto_m": alto, "caracteristicas": car}, m2, 1 + 1.9 * m2, sesgo, 14


def _escalera(rng):
    ancho, esc = _u(rng, 0.8, 1.3), rng.randint(8, 24)
    tramos = rng.choice([1, 1, 2])
    car = {
        "escalones": esc,
        "tramos": tramos,
        "descansos": rng.randint(1, 2) if tramos == 2 else rng.choice([0, 0, 1]),
        "tipo_escalones": _elegir(rng, {"chapa_labrada": 6, "metal_desplegado": 3, "otro": 1}),
        "tipo_zanca": _elegir(rng, {"pnc": 5, "plancha": 3, "tubo": 2}),
        "pilares": rng.randint(0, 4),
        "caracol": rng.random() < 0.08,
    }
    sesgo = (
        {"pnc": 1.0, "plancha": 1.15, "tubo": 0.95}[car["tipo_zanca"]]
        * (1.06 if car["tipo_escalones"] == "metal_desplegado" else 1.0)
        * (1 + 0.06 * car["descansos"])
        * (1.35 if car["caracol"] else 1.0)
    )
    reglas = 4 + 1.6 * esc * ancho + 3 * car["descansos"] + 1.5 * car["pilares"]
    return {"ancho_m": ancho, "caracteristicas": car}, esc * ancho, reglas, sesgo, 17


def _baranda(rng):
    largo = _u(rng, 2.0, 15.0)
    panel = _elegir(rng, {"verticales": 1, "horizontales": 1})
    car = {
        "inclinacion": _elegir(rng, {"horizontal": 1, "inclinada": 1}),
        "tipo_panel": panel,
        "lineas_o_barrotes": rng.randint(3, 6) if panel == "horizontales" else rng.randint(8, 12),
        "separacion_parantes_m": _u(rng, 0.9, 1.5),
        "fijacion": _elegir(rng, {"lateral": 2, "superior": 2, "zanca": 1}),
        "tramos_curvos": rng.random() < 0.10,
        "cano_redondo": rng.random() < 0.3,
    }
    sesgo = (
        (1.10 if car["inclinacion"] == "inclinada" else 1.0)
        * (1.08 if panel == "verticales" else 1.0)
        * (1.30 if car["tramos_curvos"] else 1.0)
        * (1.08 if car["cano_redondo"] else 1.0)
        * (1.05 if car["fijacion"] == "zanca" else 1.0)
    )
    return {"alto_m": largo, "caracteristicas": car}, largo, 1 + 2.4 * largo, sesgo, 9


def _alero(rng):
    vuelo, largo = _u(rng, 0.8, 1.5), _u(rng, 2.0, 8.0)
    car = {
        "forma": _elegir(rng, {"recto": 4, "curvo": 1}),
        "apoyo": _elegir(rng, {"mensulas": 1, "columnas": 1}),
        "cantidad_apoyos": rng.randint(2, 4),
    }
    sesgo = (1.30 if car["forma"] == "curvo" else 1.0) * (
        1.05 if car["apoyo"] == "columnas" else 1.0
    )
    m2 = vuelo * largo
    return (
        {"ancho_m": vuelo, "alto_m": largo, "caracteristicas": car},
        m2,
        2 + 1.8 * m2 + car["cantidad_apoyos"],
        sesgo,
        16,
    )


def _pergola(rng):
    ancho, largo = _u(rng, 3.0, 5.0), _u(rng, 3.0, 6.0)
    car = {
        "columnas": rng.randint(4, 6),
        "separacion_correas_m": _u(rng, 0.4, 0.8),
        "amurada_a_muro": rng.random() < 0.3,
    }
    sesgo = (1.10 if car["separacion_correas_m"] < 0.5 else 1.0) * (
        0.95 if car["amurada_a_muro"] else 1.0
    )
    m2 = ancho * largo
    return (
        {"ancho_m": ancho, "alto_m": largo, "caracteristicas": car},
        m2,
        3 + 1.5 * m2 + 1.5 * car["columnas"],
        sesgo,
        12,
    )


def _columna(rng):
    altura = _u(rng, 2.0, 3.5)
    car = {"base": _elegir(rng, {"placa": 2, "empotrada": 1})}
    sesgo = 1.10 if car["base"] == "empotrada" else 1.0
    return {"alto_m": altura, "caracteristicas": car}, altura, 1 + 1.2 * altura, sesgo, 15


def _mesa(rng):
    ancho, largo = _u(rng, 0.8, 1.2), _u(rng, 1.5, 3.0)
    car = {"tapa_chapa": rng.random() < 0.5, "tipo_patas": _elegir(rng, {"marco": 1, "sueltas": 1})}
    sesgo = (1.08 if car["tipo_patas"] == "marco" else 1.0) * (1.05 if car["tapa_chapa"] else 1.0)
    m2 = ancho * largo
    return (
        {"ancho_m": ancho, "alto_m": largo, "caracteristicas": car},
        m2,
        1.5 + 1.0 * m2 + (1.0 if car["tapa_chapa"] else 0.0),
        sesgo,
        12,
    )


def _parrilla(rng):
    ancho, largo = _u(rng, 0.6, 1.2), _u(rng, 0.5, 0.8)
    car = {
        "mecanismo": _elegir(rng, {"fija": 2, "regulable": 1, "malacate": 1}),
        "rejilla": _elegir(rng, {"angulo_v": 1, "redondo": 1, "planchuela": 1}),
        "brasero": rng.random() < 0.5,
    }
    sesgo = {"fija": 1.0, "regulable": 1.25, "malacate": 1.40}[car["mecanismo"]] * (
        1.10 if car["rejilla"] == "angulo_v" else 1.0
    )
    m2 = ancho * largo
    return {"ancho_m": ancho, "alto_m": largo, "caracteristicas": car}, m2, 2 + 6 * m2, sesgo, 30


def _frente_parrillero(rng):
    ancho, alto = _u(rng, 1.0, 2.2), _u(rng, 0.8, 1.6)
    car = {
        "puertas": rng.randint(1, 3),
        "movimiento_puertas": _elegir(rng, {"batiente": 3, "corrediza": 1, "guillotina": 1}),
        "tipo_hoja": _elegir(rng, {"chapa": 2, "reja": 1, "vidrio": 1}),
    }
    sesgo = (1.30 if car["movimiento_puertas"] == "guillotina" else 1.0) * (
        1.10 if car["tipo_hoja"] == "vidrio" else 1.0
    )
    m2 = ancho * alto
    return (
        {"ancho_m": ancho, "alto_m": alto, "caracteristicas": car},
        m2,
        2 + 5 * m2 + 1.5 * car["puertas"],
        sesgo,
        20,
    )


def _chimenea(rng):
    largo = _u(rng, 1.5, 6.0)
    car = {
        "tipo_chimenea": _elegir(rng, {"campana": 1, "conducto": 1, "completa": 1}),
        "material": _elegir(rng, {"chapa_negra": 2, "galvanizada": 1, "inoxidable": 1}),
        "codos": rng.randint(0, 3),
        "sombrerete": rng.random() < 0.5,
    }
    sesgo = (1.25 if car["material"] == "inoxidable" else 1.0) * (
        1.10 if car["tipo_chimenea"] == "campana" else 1.0
    )
    reglas = (
        2 + 1.5 * largo + 0.8 * car["codos"] + (1.0 if car["tipo_chimenea"] != "conducto" else 0.0)
    )
    return {"alto_m": largo, "caracteristicas": car}, largo, reglas, sesgo, 8


def _reguera(rng):
    ancho, largo = _u(rng, 0.15, 0.4), _u(rng, 3.0, 15.0)
    return (
        {"ancho_m": ancho, "alto_m": largo, "caracteristicas": {}},
        largo,
        0.5 + 1.15 * largo,
        1.0,
        10,
    )


def _rejilla(rng):
    ancho, largo = _u(rng, 0.3, 0.6), _u(rng, 0.3, 0.8)
    return {"ancho_m": ancho, "alto_m": largo, "caracteristicas": {}}, ancho * largo, 3.2, 1.0, 25


def _banco(rng):
    ancho, largo = _u(rng, 0.4, 0.6), _u(rng, 1.2, 2.0)
    return {"ancho_m": ancho, "alto_m": largo, "caracteristicas": {}}, ancho * largo, 1.7, 1.0, 10


GENERADORES: dict[str, Callable] = {
    "porton": _porton,
    "puerta": _puerta,
    "reja": _reja,
    "escalera": _escalera,
    "baranda": _baranda,
    "alero": _alero,
    "pergola": _pergola,
    "columna": _columna,
    "mesa": _mesa,
    "parrilla": _parrilla,
    "frente_parrillero": _frente_parrillero,
    "chimenea": _chimenea,
    "reguera": _reguera,
    "rejilla": _rejilla,
    "banco": _banco,
}
CANTIDADES_TIPICAS = {
    "reja": [1, 1, 2, 3, 4, 6],
    "columna": [2, 4, 6, 8],
    "rejilla": [2, 4, 6, 10],
    "porton": [1, 1, 1, 1, 2, 4],
    "puerta": [1, 1, 1, 2, 3],
    "baranda": [1, 1, 2],
    "banco": [2, 4],
}


# Qué tareas toca el sesgo propio de cada tipo (lo que las reglas no ven de ese tipo).
TAREAS_DEL_SESGO_TIPO: dict[str, tuple[str, ...]] = {
    "porton": ("armado_soldadura", "colocacion"),
    "puerta": ("armado_soldadura", "herrajes"),
    "reja": ("corte", "armado_soldadura"),
    "escalera": ("corte", "armado_soldadura", "colocacion"),
    "baranda": ("armado_soldadura", "pulido"),
    "frente_parrillero": ("armado_soldadura", "herrajes"),
}
# Cómo reparten las reglas las horas de un ítem entre tareas.
REPARTO_REGLAS = {
    "corte": 0.12,
    "armado_soldadura": 0.40,
    "pulido": 0.12,
    "pintura": 0.12,
    "colocacion": 0.24,
}
CON_HERRAJES = {"porton", "puerta", "frente_parrillero"}
PROB_REGISTRO_POR_TAREA = 0.6  # el resto de las obras anotó solo el total


def _comunes(rng: random.Random) -> tuple[dict[str, Any], dict[str, float]]:
    """Preguntas comunes a todos los tipos y el sesgo (por tarea) que las reglas no ven."""
    proceso = _elegir(rng, {"mig": 6, "electrodo": 3, "tig": 1})
    cordon = _elegir(rng, {"puntos": 2, "cordon_continuo": 6, "todo_el_contorno": 2})
    terminacion = _elegir(
        rng, {"antioxido": 3, "antioxido_esmalte": 5, "galvanizado_afuera": 2, "sin_terminacion": 1}
    )
    tercerizado = rng.choice(
        [[], [], [], ["corte_perforado"], ["plegado"], ["corte_perforado", "plegado"]]
    )
    if terminacion == "galvanizado_afuera":
        tercerizado = sorted(set(tercerizado) | {"galvanizado"})
    coloca = rng.random() < 0.85
    altura = _u(rng, 2.5, 6.0) if coloca and rng.random() < 0.3 else None
    campos = {
        "complejidad": _elegir(rng, {1: 2, 2: 5, 3: 2}),
        "proceso_soldadura": proceso,
        "tipo_cordon": cordon,
        "terminacion": terminacion,
        "tercerizado": tercerizado,
        "lleva_colocacion": coloca,
        "altura_colocacion_m": altura,
        "anclajes": rng.randint(2, 12) if coloca else None,
    }
    sesgo = {
        "armado_soldadura": (1.25 if proceso == "tig" else 1.0)
        * (1.15 if cordon == "todo_el_contorno" else 1.0),
        "pulido": (1.20 if proceso == "tig" else 1.0)
        * (1.30 if cordon == "todo_el_contorno" else 1.0),
        # las reglas cuentan pintura aunque el galvanizado se haga afuera
        "pintura": 0.4 if terminacion == "galvanizado_afuera" else 1.0,
        "colocacion": 1.35 if altura and altura > 3 else 1.0,
    }
    return campos, sesgo


def _reparto(tipo: str, item: dict[str, Any]) -> dict[str, float]:
    reparto = dict(REPARTO_REGLAS)
    if tipo in CON_HERRAJES:
        reparto["herrajes"] = 0.05
    if not item["lleva_colocacion"]:
        reparto.pop("colocacion")
    if item["terminacion"] == "sin_terminacion":
        reparto.pop("pintura")
    total = sum(reparto.values())
    return {t: v / total for t, v in reparto.items()}


def generar_historial(
    cantidades: dict[str, int] | None = None, semilla: int = 42
) -> list[dict[str, Any]]:
    """Entradas {item, horas_reglas, horas_reales, registro_completo, es_medido, por_tarea?}.

    Un 60 % de las obras trae las horas separadas por tarea (`por_tarea`); el resto solo el
    total, como pasa en el cuaderno. Las obras con registro incompleto pierden una tarea y
    su total queda corto.
    """
    rng = random.Random(semilla)
    cantidades = CANTIDADES_POR_DEFECTO if cantidades is None else cantidades
    entradas, id_, calculo, nro = [], 0, 1, 0
    for tipo, n in cantidades.items():
        for _ in range(n):
            id_ += 1
            nro += 1
            if nro > rng.randint(1, 3):  # cada cálculo ficticio tiene 1 a 3 ítems
                calculo, nro = calculo + 1, 1
            comunes, sesgo_comun = _comunes(rng)
            propios, _medida, reglas_unidad, sesgo_tipo, kg_por_medida = GENERADORES[tipo](rng)
            cantidad = rng.choice(CANTIDADES_TIPICAS.get(tipo, [1]))
            medida = _medida if _medida > 0 else 1.0
            peso = round(medida * kg_por_medida * rng.uniform(0.8, 1.2) * cantidad, 1)
            uniones = max(4, int(peso / rng.uniform(4, 7)))
            item = {
                "id": id_,
                "calculo_id": calculo,
                "nro_item": nro,
                "tipo_trabajo": tipo,
                "nombre": f"{tipo.replace('_', ' ').capitalize()} ficticio {id_}",
                "cantidad": cantidad,
                **comunes,
                **propios,
                "peso_kg": peso,
                "uniones": uniones,
                "metros_perfil": _talvez(rng, round(peso / rng.uniform(2.0, 4.0), 1), 0.3),
                "metros_soldadura": _talvez(rng, round(uniones * rng.uniform(0.15, 0.3), 1), 0.4),
                "n_cortes": _talvez(rng, int(uniones * rng.uniform(0.8, 1.2)), 0.5),
            }
            item = {k: v for k, v in item.items() if v is not None}
            complejidad = item["complejidad"]
            reglas = reglas_unidad * cantidad**CURVA * COMPLEJIDAD_REGLAS[complejidad]
            tareas_del_sesgo = TAREAS_DEL_SESGO_TIPO.get(tipo, ("armado_soldadura",))
            por_tarea = {}
            for tarea, parte in _reparto(tipo, item).items():
                reglas_t = reglas * parte
                real_t = (
                    reglas_t
                    * sesgo_comun.get(tarea, 1.0)
                    * (sesgo_tipo if tarea in tareas_del_sesgo else 1.0)
                    * COMPLEJIDAD_REAL[complejidad]
                    / COMPLEJIDAD_REGLAS[complejidad]
                    * rng.gauss(1, 0.07)
                )
                por_tarea[tarea] = {
                    "horas_reales": round(real_t, 2),
                    "horas_reglas": round(reglas_t, 2),
                }

            completo = rng.random() > 0.05
            if not completo:  # una etapa sin registrar: no está y el total queda corto
                por_tarea.pop(rng.choice([t for t in por_tarea if t != "armado_soldadura"]))
            reales_total = sum(h["horas_reales"] for h in por_tarea.values())
            entrada = {
                "item": item,
                "horas_reglas": round(reglas, 2),
                "horas_reales": round(reales_total, 2),
                "registro_completo": completo,
                "es_medido": rng.random() > 0.10,
                "ficticio": True,
            }
            if rng.random() < PROB_REGISTRO_POR_TAREA:
                entrada["por_tarea"] = por_tarea
            entradas.append(entrada)
    return entradas


if __name__ == "__main__":
    destino = Path("datos/historial_ficticio.json")
    destino.parent.mkdir(exist_ok=True)
    datos = generar_historial()
    destino.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(datos)} ítems ficticios guardados en {destino}")
