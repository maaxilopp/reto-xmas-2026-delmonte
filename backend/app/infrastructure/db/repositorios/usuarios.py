from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Usuario


class UsuarioRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def obtener(self, id: int) -> Usuario | None:
        return self.db.get(Usuario, id)

    def obtener_por_cedula(self, cedula: str) -> Usuario | None:
        return self.db.scalar(select(Usuario).where(Usuario.cedula == cedula))
