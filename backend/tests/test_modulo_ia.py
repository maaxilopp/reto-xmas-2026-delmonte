import httpx
import pytest

from app.core.config import settings
from app.infrastructure.clientes.modulo_ia import factor_analogia


@pytest.fixture(autouse=True)
def _url_de_la_ia(monkeypatch):
    monkeypatch.setattr(settings, "modulo_ia_url", "http://ia")


def test_manda_el_pedido_al_endpoint_de_la_ia():
    vistos = []

    def responder(request: httpx.Request) -> httpx.Response:
        vistos.append((request.method, request.url.path))
        return httpx.Response(200, json={"usa_knn": False})

    r = factor_analogia({"item": {}, "historial": []}, transport=httpx.MockTransport(responder))

    assert vistos == [("POST", "/api/v1/factor-analogia")]
    assert r["usa_knn"] is False


def test_error_del_modulo_se_propaga():
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        factor_analogia({}, transport=transport)
