from fastapi.testclient import TestClient

from app.main import app


def test_swagger_y_openapi_bajo_api_v1():
    cliente = TestClient(app)
    assert cliente.get("/api/v1/docs").status_code == 200
    esquema = cliente.get("/api/v1/openapi.json")
    assert esquema.status_code == 200
    assert "/api/v1/auth/login" in esquema.json()["paths"]
    assert cliente.get("/docs").status_code == 404
