import pytest
from fastapi.testclient import TestClient

from app.core.config import settings

SECRETO_TEST = "secreto-solo-para-tests-0123456789abcdef"


def hacer_token(secreto: str = SECRETO_TEST, **cambios) -> str:
    import time

    import jwt

    payload = {"sub": "1", "tipo": "acceso", "exp": int(time.time()) + 600, **cambios}
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, secreto, algorithm="HS256")


@pytest.fixture(autouse=True)
def _auth(request, monkeypatch):
    """Secreto de prueba y token válido en los TestClient de módulo (los de test_auth no)."""
    monkeypatch.setattr(settings, "jwt_secreto", SECRETO_TEST)
    for valor in vars(request.module).values():
        if isinstance(valor, TestClient):
            valor.headers["Authorization"] = f"Bearer {hacer_token()}"
