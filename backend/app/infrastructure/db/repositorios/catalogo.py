import hashlib
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import Parametro, ReglaTiempo, Rol, Tarea, TipoTrabajo


class CatalogoRepositorio:
    """Lecturas del catálogo y la base de conocimiento (solo lectura)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def reglas_activas(self) -> list[ReglaTiempo]:
        consulta = (
            select(ReglaTiempo)
            .join(Tarea, ReglaTiempo.tarea_id == Tarea.id)
            .where(ReglaTiempo.activa.is_(True), Tarea.activa.is_(True))
            .order_by(ReglaTiempo.id)
        )
        return list(self.db.scalars(consulta))

    def roles_activos(self) -> list[Rol]:
        return list(self.db.scalars(select(Rol).where(Rol.activo.is_(True)).order_by(Rol.id)))

    def nombres_de_roles(self) -> dict[int, str]:
        return {r.id: r.nombre for r in self.db.scalars(select(Rol))}

    def codigos_de_tipo_trabajo(self) -> dict[int, str]:
        return {t.id: t.codigo for t in self.db.scalars(select(TipoTrabajo))}

    def nombres_de_tareas(self) -> dict[int, str]:
        return {t.id: t.nombre for t in self.db.scalars(select(Tarea))}

    def parametros(self) -> dict[str, str]:
        return {p.clave: p.valor for p in self.db.scalars(select(Parametro))}

    def tarea_por_regla(self) -> dict[int, int]:
        return {r.id: r.tarea_id for r in self.db.scalars(select(ReglaTiempo))}

    def roles_por_clave(self) -> dict[str, int]:
        """Rol por la clave del Core: 'medio oficial' -> 'medio_oficial', 'peón' -> 'peon'."""
        claves = {}
        for r in self.roles_activos():
            n = unicodedata.normalize("NFD", r.nombre).encode("ascii", "ignore").decode()
            claves[n.lower().replace(" ", "_")] = r.id
        return claves

    def version_reglas(self) -> str:
        """Huella de las reglas y factores vigentes: si cambia una regla o un factor, cambia."""
        partes = [
            f"{r.id}:{r.tarea_id}:{r.se_cuenta_por}:{r.condicion}:{r.preparacion_min}:"
            f"{r.min_oficial}:{r.min_medio_oficial}:{r.min_peon}"
            for r in self.reglas_activas()
        ]
        partes += [f"{k}={v}" for k, v in sorted(self.parametros().items())]
        return "reglas-" + hashlib.sha1("|".join(partes).encode()).hexdigest()[:12]
