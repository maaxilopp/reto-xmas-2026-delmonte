from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.db import session

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    # No toca la base a propósito: lo usan las sondas de k8s y una caída de la base no
    # debe reiniciar el pod.
    return {"status": "ok"}


@router.get("/health/db")
def health_db() -> dict[str, str]:
    """Verifica que el módulo llega a la base (`SELECT 1`)."""
    try:
        with session.nueva_sesion() as db:
            db.execute(text("SELECT 1"))
    except (session.BaseNoConfigurada, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="No se pudo conectar a la base") from None
    return {"status": "ok", "db": "ok"}
