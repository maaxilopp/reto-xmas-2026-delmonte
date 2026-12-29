from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Rol


class RolRepositorio:
    def __init__(self, db: Session):
        self.db = db

    def listar(self, incluir_inactivos: bool = False) -> list[Rol]:
        q = select(Rol).order_by(Rol.id)
        if not incluir_inactivos:
            q = q.where(Rol.activo)
        return list(self.db.scalars(q))

    def obtener(self, id: int) -> Rol | None:
        return self.db.get(Rol, id)

    def obtener_por_nombre(self, nombre: str) -> Rol | None:
        return self.db.scalar(select(Rol).where(Rol.nombre == nombre))

    def nuevo(self, nombre: str) -> Rol:
        rol = Rol(nombre=nombre, activo=True)
        self.db.add(rol)
        return rol

    def guardar(self) -> None:
        self.db.commit()
