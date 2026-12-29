import httpx
import pytest

from app.infrastructure.clientes.modulo_determinista import estimar


def test_estimar_devuelve_respuesta_del_modulo():
    def responder(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/estimaciones"
        return httpx.Response(200, json={"horas_sugeridas": 3.025, "confianza": "baja"})

    r = estimar({"tareas": []}, transport=httpx.MockTransport(responder))
    assert r["horas_sugeridas"] == 3.025


def test_error_del_modulo_se_propaga():
    transport = httpx.MockTransport(lambda req: httpx.Response(422, json={"detail": "x"}))
    with pytest.raises(httpx.HTTPStatusError):
        estimar({"tareas": []}, transport=transport)


def test_reenvia_el_token_del_usuario():
    vistos = []

    def responder(request: httpx.Request) -> httpx.Response:
        vistos.append(request.headers.get("authorization"))
        return httpx.Response(200, json={})

    estimar({}, token="abc", transport=httpx.MockTransport(responder))
    estimar({}, transport=httpx.MockTransport(responder))
    assert vistos == ["Bearer abc", None]
