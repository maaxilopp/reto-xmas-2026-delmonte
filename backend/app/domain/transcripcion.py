"""Saca tareas, roles y horas del texto transcripto de un audio del taller.

Sin IA: números + palabras clave. Lo que no se entiende queda en None para que la oficina
lo complete al confirmar; nunca se inventan horas.
"""

import re
import unicodedata
from decimal import Decimal

_PALABRAS_NUMERO = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
}  # fmt: skip
_NUM = r"(\d+(?:[.,]\d+)?|" + "|".join(_PALABRAS_NUMERO) + r")"
_Y_MEDIA = r"(\s+y\s+media)?"

# Un número solo cuenta como horas con unidad ("4 hs") o seguido de "de <tarea>" ("2 de pintura").
_CON_UNIDAD = re.compile(rf"\b{_NUM}{_Y_MEDIA}\s*(?:horas?|hs?)\b{_Y_MEDIA}")
_HORA_Y_MEDIA = re.compile(r"\bhora y media\b")
_MEDIA_HORA = re.compile(r"\bmedia hora\b")
_DE_TAREA = re.compile(rf"\b{_NUM}{_Y_MEDIA}\s+de\s+(\w+)")

_SINONIMOS_TAREA = {
    "soldadura": r"sold(?:ar|ando|e|o|adura|aron|amos|ado)",
    "pintura": r"pint(?:ar|ando|e|o|ura|aron|amos|ado)",
    "corte": r"cort(?:ar|ando|e|o|aron|amos|ado)",
    "colocacion": r"coloc(?:ar|ando|ado|acion|aron|amos)|coloque|instal(?:ar|ando|ado|acion|e|o)",
    "armado": r"arm(?:ar|ando|ado|e|o|aron|amos)",
    "amolado": r"amol(?:ar|ando|ado|e|o)",
    "traslado": r"trasl(?:ado|adar|adando|ade|ado)|flete",
}
_SINONIMOS_ROL = {
    "medio oficial": r"medio[\s-]oficial(?:es)?",
    "oficial": r"oficial(?:es)?",
    "peon": r"peon(?:es)?|ayudante(?:s)?",
}

# " y " separa tareas solo si sigue otra (un rol o "<número> horas/de"); "3 horas y media" no.
_Y_NUEVA_TAREA = (
    r"\s+y\s+(?=(?:(?:el|la|los|las)\s+)?(?:medio[\s-]oficial|oficial|pe[oó]n|ayudante)"
    rf"|{_NUM}{_Y_MEDIA}\s*(?:horas?|hs?|de)\b)"
)
_SEPARADOR = re.compile(
    r"(?<!\d)[,.;]|[,.;](?!\d)|\b(?:despu[eé]s|luego|adem[aá]s)\b|" + _Y_NUEVA_TAREA,
    re.IGNORECASE,
)


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_tildes if not unicodedata.combining(c)).lower()


def _numero(valor: str) -> Decimal:
    if valor in _PALABRAS_NUMERO:
        return Decimal(_PALABRAS_NUMERO[valor])
    return Decimal(valor.replace(",", "."))


def _formatear(horas: Decimal) -> str:
    texto = format(horas.normalize(), "f")
    return texto if "." in texto else f"{texto}.0"


def _primera(frase: str, patrones: dict[str, str]) -> str | None:
    """Clave del patrón que aparece primero en la frase (por posición)."""
    encontradas = [
        (m.start(), clave)
        for clave, patron in patrones.items()
        if (m := re.search(rf"\b(?:{patron})\b", frase))
    ]
    return min(encontradas)[1] if encontradas else None


def _patrones(sinonimos: dict[str, str], catalogo: dict[str, int]) -> dict[str, str]:
    """Sinónimos fijos más los nombres del catálogo tal cual."""
    return sinonimos | {n: re.escape(n) for n in catalogo if n not in sinonimos}


def _horas(frase: str, patrones_tarea: dict[str, str]) -> Decimal | None:
    if m := _CON_UNIDAD.search(frase):
        return _numero(m[1]) + (Decimal("0.5") if m[2] or m[3] else 0) or None
    if _HORA_Y_MEDIA.search(frase):
        return Decimal("1.5")
    if _MEDIA_HORA.search(frase):
        return Decimal("0.5")
    for m in _DE_TAREA.finditer(frase):
        if _primera(m[3], patrones_tarea):
            return _numero(m[1]) + (Decimal("0.5") if m[2] else 0) or None
    return None


def identificar_horas(
    texto: str, tareas: dict[str, int], roles: dict[str, int]
) -> list[dict[str, int | str | None]]:
    """Registros de horas propuestos, uno por frase con algo reconocible.

    `tareas` y `roles` son el catálogo {nombre: id}. Formato de salida:
    [{"tarea_id": 3, "rol_id": 1, "horas": "4.0", "frase": "4 horas soldando"}]
    """
    tareas_norm = {_normalizar(n): i for n, i in tareas.items()}
    roles_norm = {_normalizar(n): i for n, i in roles.items()}
    patrones_tarea = _patrones(_SINONIMOS_TAREA, tareas_norm)
    patrones_rol = _patrones(_SINONIMOS_ROL, roles_norm)

    registros: list[dict[str, int | str | None]] = []
    for pedazo in _SEPARADOR.split(texto):
        frase = (pedazo or "").strip()
        normal = _normalizar(frase)
        # shortcut: un rol/tarea por frase (el primero); separar si la oficina lo pide
        tarea = _primera(normal, patrones_tarea)
        rol = _primera(normal, patrones_rol)
        horas = _horas(normal, patrones_tarea)
        if tarea is None and rol is None and horas is None:
            continue
        registros.append(
            {
                "tarea_id": tareas_norm.get(tarea) if tarea else None,
                "rol_id": roles_norm.get(rol) if rol else None,
                "horas": _formatear(horas) if horas is not None else None,
                "frase": frase,
            }
        )
    return registros
