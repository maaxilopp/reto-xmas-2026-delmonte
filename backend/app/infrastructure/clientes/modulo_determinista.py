"""Cliente HTTP del módulo determinista (repo estimation-calculation-core)."""

import httpx

from app.core.config import settings


def estimar(
    payload: dict, token: str | None = None, transport: httpx.BaseTransport | None = None
) -> dict:
    """POST /api/v1/estimaciones. `token`: el JWT del usuario (el Core lo exige).

    Lanza httpx.HTTPError si el módulo no responde o da error.
    """
    with httpx.Client(
        base_url=settings.modulo_determinista_url, timeout=10, transport=transport
    ) as client:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        r = client.post("/api/v1/estimaciones", json=payload, headers=headers)
        r.raise_for_status()
        return r.json()
