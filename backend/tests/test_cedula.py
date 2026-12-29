import pytest

from app.domain.cedula import normalizar_cedula


@pytest.mark.parametrize(
    "texto, esperada",
    [
        ("12345672", "12345672"),
        ("1.234.567-2", "12345672"),
        (" 1 234 567 2 ", "12345672"),
        ("45678905", "45678905"),
        ("012345672", "12345672"),  # ceros adelante
    ],
)
def test_validas(texto, esperada):
    assert normalizar_cedula(texto) == esperada


def test_siete_digitos():
    # Cédula de 7 dígitos: el cuerpo (6) se rellena con ceros hasta 7 antes de calcular.
    cuerpo = "123456"
    suma = sum(int(d) * p for d, p in zip(cuerpo.zfill(7), (2, 9, 8, 7, 6, 3, 4), strict=True))
    cedula = cuerpo + str((10 - suma % 10) % 10)
    assert normalizar_cedula(cedula) == cedula
    assert normalizar_cedula(f"{cedula[0]}.{cedula[1:4]}.{cedula[4:]}") == cedula


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "12345673",  # verificador mal
        "1234567",  # 7 dígitos con verificador mal
        "123456",  # muy corta
        "123456789",  # muy larga
        "1234567a",
        "1234567\n2",
        "12345672\n",
        "١٢٣٤٥٦٧٢",  # dígitos arábigos
        "12345672²",
        "1_234_567_2",
        "+12345672",
        "1,234,567-2",
        "0000000",
        "...",
    ],
)
def test_invalidas(texto):
    with pytest.raises(ValueError):
        normalizar_cedula(texto)
