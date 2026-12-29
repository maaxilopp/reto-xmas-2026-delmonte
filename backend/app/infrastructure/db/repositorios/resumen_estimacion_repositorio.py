from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.resumen_estimacion import DetalleResumenEntrada, NivelConfianza
from app.infrastructure.db.models.calculo import Calculo
from app.infrastructure.db.models.catalogo import Rol
from app.infrastructure.db.models.estimacion import DetalleEstimacion, Estimacion


class ResumenEstimacionRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_por_id(self, estimacion_id: int) -> dict[str, object] | None:
        # Bloquea el cálculo hasta el commit: no se mezcla con un ajuste de horas en curso.
        fila = self.db.execute(
            select(Estimacion, Calculo.estado)
            .join(Calculo, Calculo.id == Estimacion.calculo_id)
            .where(Estimacion.id == estimacion_id)
            .with_for_update(of=Calculo)
        ).first()
        if fila is None:
            return None
        est, estado = fila
        return {
            "id": est.id,
            "calculo_id": est.calculo_id,
            "calculo_estado": estado,
            "metodo": est.metodo,
            "confianza": est.confianza,
        }

    def obtener_detalles_estimacion(self, estimacion_id: int) -> list[DetalleResumenEntrada]:
        est = self.db.scalar(select(Estimacion).where(Estimacion.id == estimacion_id))
        metodo_est = est.metodo if est is not None else "reglas"
        confianza_est = est.confianza if est is not None else None

        stmt = (
            select(DetalleEstimacion, Rol.nombre)
            .join(Rol, Rol.id == DetalleEstimacion.rol_id)
            .where(DetalleEstimacion.estimacion_id == estimacion_id)
            .order_by(DetalleEstimacion.id.asc())
        )
        filas = self.db.execute(stmt).all()

        resultado: list[DetalleResumenEntrada] = []
        for detalle, nombre_rol in filas:
            horas_efectivas = (
                detalle.horas_ajustadas
                if detalle.horas_ajustadas is not None
                else detalle.horas_sugeridas
            )
            metodo_detalle = getattr(detalle, "metodo", None) or metodo_est
            uso_knn = metodo_detalle == "reglas_knn" or (detalle.factor_analogia is not None)
            confianza_detalle = getattr(detalle, "confianza_ia", None)
            if confianza_detalle is None and uso_knn:
                confianza_detalle = confianza_est

            resultado.append(
                DetalleResumenEntrada(
                    rol=nombre_rol,
                    horas=horas_efectivas,
                    horas_min=detalle.horas_min,
                    horas_max=detalle.horas_max,
                    uso_knn=uso_knn,
                    confianza_ia=confianza_detalle,
                )
            )
        return resultado

    def persistir_resumen_estimacion(
        self,
        *,
        estimacion_id: int,
        total_horas: Decimal,
        horas_min: Decimal | None,
        horas_max: Decimal | None,
        confianza: NivelConfianza,
    ) -> None:
        est = self.db.scalar(select(Estimacion).where(Estimacion.id == estimacion_id))
        if est is None:
            return
        est.total_horas = total_horas
        est.horas_min = horas_min
        est.horas_max = horas_max
        est.confianza = confianza
        self.db.commit()
