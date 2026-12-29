"""Toda ruta de /api/v1 pide sesión, salvo la lista explícita de públicas."""

import re

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.sin_sesion

PUBLICAS = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/archivos/descargar"),
}
METODOS = {"get", "post", "put", "patch", "delete"}


def _rutas() -> set[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return {
        (metodo.upper(), ruta)
        for ruta, ops in paths.items()
        for metodo in ops
        if metodo in METODOS and ruta.startswith("/api/v1")
    }


def test_se_encuentran_todas_las_rutas():
    rutas = _rutas()
    # Las públicas tienen que existir (si no, la lista de arriba quedó vieja)...
    assert PUBLICAS <= rutas
    # ...y se ven todas (hoy son 47; si baja mucho, algo no se está viendo).
    assert len(rutas) > 40


def test_sin_token_todo_da_401_salvo_las_publicas():
    cliente = TestClient(app, raise_server_exceptions=False)
    abiertas = []
    for metodo, ruta in sorted(_rutas() - PUBLICAS):
        url = re.sub(r"\{[^}]+\}", "1", ruta)
        if cliente.request(metodo, url).status_code != 401:
            abiertas.append(f"{metodo} {ruta}")
    assert not abiertas, f"Rutas sin protección: {abiertas}"
