from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.estimar_calculo import DetalleCalculado, TipoEstimacion
from app.infrastructure.db.models import DetalleEstimacion, Estimacion, Referencia


class NuevaEstimacionRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def crear(
        self,
        calculo_id: int,
        margen_pct: Decimal,
        version_reglas: str,
        detalles: list[tuple[int, DetalleCalculado]],
        total_horas: Decimal,
        aviso: str | None = None,
        horas_min: Decimal | None = None,
        horas_max: Decimal | None = None,
        confianza: str = "por_parametros",
        *,
        tipo: TipoEstimacion,
        metodo: str = "reglas",
        version_modelo: str | None = None,
        referencias=(),
    ) -> Estimacion:
        """Guarda una estimación nueva (nunca pisa las anteriores). No hace commit."""
        estimacion = Estimacion(
            calculo_id=calculo_id,
            margen_error_pct=margen_pct,
            tipo=tipo,
            es_definitiva=False,  # se marca al aprobar el cálculo, no acá
            version_reglas=version_reglas,
            metodo=metodo,
            version_modelo=version_modelo,
            total_horas=total_horas,
            aviso=aviso,
            horas_min=horas_min,
            horas_max=horas_max,
            confianza=confianza,
            detalles=[
                DetalleEstimacion(
                    item_id=item_id,
                    tarea_id=d.tarea_id,
                    rol_id=d.rol_id,
                    regla_id=d.regla_id,
                    explicacion=d.explicacion,
                    horas_reglas=d.horas_reglas,
                    factor_analogia=d.factor_analogia,
                    horas_sugeridas=d.horas_sugeridas,
                    horas_min=d.horas_min,
                    horas_max=d.horas_max,
                    metodo=d.metodo,
                )
                for item_id, d in detalles
            ],
        )
        self.db.add(estimacion)
        self.db.flush()  # para que la base asigne el id y la fecha
        self.db.add_all(
            Referencia(
                estimacion_id=estimacion.id,
                item_id=r.item_id,
                item_historico_id=r.item_historico_id,
                similitud=r.similitud,
                ratio=r.ratio,
                posicion=r.posicion,
            )
            for r in referencias
        )
        self.db.flush()
        self.db.refresh(estimacion)
        return estimacion
