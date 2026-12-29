import pytest

from app.domain.transcripcion import identificar_horas

TAREAS = {"Corte": 1, "Soldadura": 2, "Pintura": 3, "Colocación": 4, "Amolado": 5}
ROLES = {"Oficial": 1, "Medio oficial": 2, "Peón": 3}


def _sin_frase(texto: str) -> list[tuple]:
    return [
        (r["tarea_id"], r["rol_id"], r["horas"]) for r in identificar_horas(texto, TAREAS, ROLES)
    ]


def test_ejemplo_del_ticket():
    texto = "hoy estuve 4 horas soldando el portón con Pedro, el peón hizo 2 de pintura"
    assert identificar_horas(texto, TAREAS, ROLES) == [
        {
            "tarea_id": 2,
            "rol_id": None,
            "horas": "4.0",
            "frase": "hoy estuve 4 horas soldando el portón con Pedro",
        },
        {"tarea_id": 3, "rol_id": 3, "horas": "2.0", "frase": "el peón hizo 2 de pintura"},
    ]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("el oficial cortó caños 3 horas", [(1, 1, "3.0")]),
        ("hora y media de pintura con el ayudante", [(3, 3, "1.5")]),
        ("media hora amolando", [(5, None, "0.5")]),
        ("2,5 hs colocando la reja", [(4, None, "2.5")]),
        ("tres horas y media soldando", [(2, None, "3.5")]),
        ("el medio oficial estuvo 5 horas pintando", [(3, 2, "5.0")]),
        ("2 horas arreglando la amoladora", [(None, None, "2.0")]),
        ("soldé un portón de 3 metros", [(2, None, None)]),
        ("4 horas soldando y 2 horas pintando", [(2, None, "4.0"), (3, None, "2.0")]),
        ("3 horas soldando y 2 de pintura", [(2, None, "3.0"), (3, None, "2.0")]),
        (
            "el oficial 3 horas de corte y el peón 2 horas de corte",
            [(1, 1, "3.0"), (1, 3, "2.0")],
        ),
        ("tres horas y media soldando y pintando", [(2, None, "3.5")]),
        ("0 horas de pintura", [(3, None, None)]),
        (
            "Corté 6 horas. Después el peón instaló una hora y media",
            [(1, None, "6.0"), (4, 3, "1.5")],
        ),
    ],
)
def test_frases_realistas(texto, esperado):
    assert _sin_frase(texto) == esperado


def test_tarea_conocida_pero_fuera_del_catalogo_queda_vacia():
    assert _sin_frase("estuve 2 horas armando el marco") == [(None, None, "2.0")]


@pytest.mark.parametrize("texto", ["", "hoy llovió y no se pudo hacer nada", "con Pedro"])
def test_sin_nada_reconocible_devuelve_lista_vacia(texto):
    assert identificar_horas(texto, TAREAS, ROLES) == []
