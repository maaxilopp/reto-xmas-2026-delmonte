"""Cédula de identidad uruguaya. Misma regla que `cedula.ts` del front."""

import re

# Como se guarda en la base: 7 u 8 números, sin ceros adelante.
CEDULA_REGEX = "^[1-9][0-9]{6,7}$"

_PESOS = (2, 9, 8, 7, 6, 3, 4)


def normalizar_cedula(texto: str) -> str:
    """Devuelve la cédula como se guarda en la base. ValueError si no es válida."""
    # Solo dígitos ASCII y los separadores habituales; str.isdigit aceptaría otros Unicode.
    if not re.fullmatch(r"[0-9.\- ]+", texto):
        raise ValueError("La cédula solo puede tener números, puntos, guion y espacios")
    cedula = re.sub(r"[.\- ]", "", texto).lstrip("0")
    if not re.fullmatch(CEDULA_REGEX, cedula):
        raise ValueError("La cédula tiene que tener 7 u 8 números")
    cuerpo = cedula[:-1].zfill(7)
    suma = sum(int(d) * p for d, p in zip(cuerpo, _PESOS, strict=True))
    if int(cedula[-1]) != (10 - suma % 10) % 10:
        raise ValueError("El dígito verificador de la cédula no es correcto")
    return cedula
