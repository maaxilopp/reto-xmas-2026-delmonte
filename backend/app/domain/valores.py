"""Valores cerrados del dominio. Los usan los modelos (CHECK) y los schemas (validación).

Las listas son las unificadas con el equipo de IA (#41), a validar con el cliente: si cambia una,
va con su migración.
"""

from decimal import Decimal

RUBROS = ("taller", "pintura", "colocacion", "traslado")  # rubros de mano de obra
PROCESO_SOLDADURA = ("electrodo", "mig", "tig")
TIPO_CORDON = ("puntos", "cordon_continuo", "todo_el_contorno")
TERMINACION = ("sin_terminacion", "antioxido", "antioxido_esmalte", "galvanizado_afuera")
TERCERIZADO = (  # se mandan a hacer afuera
    "corte_perforado",
    "plegado",
    "curvado",
    "cilindrado",
    "galvanizado",
    "motor",
    "otro",
)
COMPLEJIDAD = ("sencillo", "intermedio", "complejo")
FAMILIA_MATERIAL = ("perfil", "chapa", "herraje", "insumo")  # catálogo de materiales (#11)

# Qué puede contar una regla de tiempo (`regla_tiempo.se_cuenta_por`). Son los campos que el
# módulo determinista sabe leer del ítem: totales del ítem, medidas de una unidad y especiales.
CAMPOS_CONTABLES = (
    "uniones",
    "anclajes",
    "cant_herrajes",
    "peso_kg",
    "metros_perfil",
    "cantidad_barras",
    "m2_chapa",
    "superficie_m2",
    "n_cortes",
    "perforaciones",
    "metros_soldadura",
    "ancho_m",
    "alto_m",
    "unidad",
    "item",
    "km",
)

# Preguntas propias de cada tipo de trabajo (van en item.caracteristicas, JSON).
# Clave: tipo_trabajo.codigo. Valor: pregunta -> tuple de valores permitidos, `int` (entero
# no negativo), `Decimal` (número con decimales, no negativo) o `bool` (sí/no).
# Son las de #41 (Excel de tipologías); los valores van en minúscula y sin tildes:
# existe "corredizo", no "Corredizo" ni "corrediza".
_MOVIMIENTO = ("batiente", "corredizo", "basculante")
_TIPO_HOJA = ("reja", "ciega", "celosia", "francesa")
Pregunta = tuple[str, ...] | type
CARACTERISTICAS_POR_TIPO: dict[str, dict[str, Pregunta]] = {
    "porton": {
        "movimiento": _MOVIMIENTO,
        "tipo_hoja": _TIPO_HOJA,
        "cantidad_hojas": int,
        "chapa_doble": bool,
        "puerta_peatonal": bool,
        "automatizacion_por_herreria": bool,
    },
    "puerta": {
        "movimiento": ("batiente", "corredizo"),
        "tipo_hoja": _TIPO_HOJA,
        "cantidad_hojas": int,
        "chapa_doble": bool,
        "pano_fijo": bool,
    },
    "reja": {
        "diseno": ("verticales", "horizontales", "cuadricula", "con_diseno"),
        "separacion_cm": Decimal,
        "fijacion": ("amurada", "atornillada", "soldada"),
    },
    "escalera": {
        "escalones": int,
        "tipo_escalones": ("chapa_labrada", "metal_desplegado", "otro"),
        "tipo_zanca": ("pnc", "plancha", "tubo"),
        "tramos": int,
        "descansos": int,
        "pilares": int,
        "caracol": bool,
    },
    "baranda": {
        "inclinacion": ("horizontal", "inclinada"),
        "tipo_panel": ("verticales", "horizontales"),
        "lineas_o_barrotes": int,
        "separacion_parantes_m": Decimal,
        "fijacion": ("lateral", "superior", "zanca"),
        "tramos_curvos": bool,
        "cano_redondo": bool,
    },
    "alero": {
        "forma": ("recto", "curvo"),  # el curvado se terceriza
        "apoyo": ("mensulas", "columnas"),
        "cantidad_apoyos": int,
        "cubierta_por_herreria": bool,
    },
    "pergola": {
        "columnas": int,
        "separacion_correas_m": Decimal,
        "cubierta_por_herreria": bool,
        "amurada_a_muro": bool,
    },
    "columna": {"base": ("placa", "empotrada")},
    "mesa": {"tapa_chapa": bool, "tipo_patas": ("marco", "sueltas")},
    "parrilla": {
        "mecanismo": ("fija", "regulable", "malacate"),
        "rejilla": ("angulo_v", "redondo", "planchuela"),
        "brasero": bool,
    },
    "frente_parrillero": {
        "puertas": int,
        "movimiento_puertas": ("batiente", "corredizo", "guillotina"),
        "tipo_hoja": ("chapa", "reja", "vidrio"),
        "accesorios": int,
    },
    "chimenea": {
        "tipo_chimenea": ("campana", "conducto", "completa"),
        "material": ("chapa_negra", "galvanizada", "inoxidable"),
        "codos": int,
        "sombrerete": bool,
    },
    "reguera": {},
    "rejilla": {},
    "banco": {},
    "varios": {},
}

# Formato de regla_tiempo.condicion, evaluable por el determinista:
#   campo=valor; campo2=valor1|valor2; campo3<=60
# Separador ";", alternativas "|", operadores = != < <= > >=.
_COND = r"[a-z_]+(=|!=|<=|>=|<|>)[a-z0-9_.|]+"
CONDICION_REGEX = rf"^{_COND}( *; *{_COND})*$"
