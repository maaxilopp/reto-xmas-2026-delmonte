import httpx

from app.core.config import settings


def factor_analogia(payload: dict, transport: httpx.BaseTransport | None = None) -> dict:
    with httpx.Client(base_url=settings.modulo_ia_url, timeout=10, transport=transport) as client:
        r = client.post("/api/v1/factor-analogia", json=payload)
        r.raise_for_status()
        return r.json()
