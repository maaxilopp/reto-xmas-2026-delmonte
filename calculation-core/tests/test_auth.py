import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.infrastructure.db.session import get_db
from app.main import app
from tests.conftest import hacer_token
from tests.test_api import SesionVacia

URL = "/api/v1/estimaciones"
BODY = {
    "tareas": [
        {"tiempo_fijo_min": 30, "minutos_por_unidad": 8, "factor_complejidad": 1, "cantidad": 1}
    ]
}


@pytest.fixture
def client():
    # El endpoint lee parámetros de la base aun con tareas manuales: base vacía falsa.
    app.dependency_overrides[get_db] = SesionVacia
    yield TestClient(app)
    app.dependency_overrides.clear()


def _post(client, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post(URL, json=BODY, headers=headers)


@pytest.mark.parametrize(
    "token",
    [
        None,
        "token.inventado.x",
        hacer_token(secreto="otro-secreto-distinto-0123456789abcdef"),
        hacer_token(exp=int(time.time()) - 10),
        hacer_token(tipo="refresh"),
        hacer_token(sub="abc"),
        hacer_token(sub="0"),
        hacer_token(sub=None),
    ],
)
def test_token_invalido_401(client, token):
    r = _post(client, token)
    assert r.status_code == 401
    assert r.json() == {"detail": "Sesión inválida o vencida"}
    assert r.headers["www-authenticate"] == "Bearer"


def test_token_valido_200(client):
    assert _post(client, hacer_token()).status_code == 200


def test_health_sin_token_200(client):
    assert client.get("/api/v1/health").status_code == 200


def test_sin_secreto_503(client, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secreto", "")
    r = _post(client, hacer_token())
    assert r.status_code == 503
    assert r.json() == {"detail": "JWT_SECRETO sin configurar"}
