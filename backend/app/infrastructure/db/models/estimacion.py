"""Parte B: cada estimación del cálculo, su detalle por ítem/tarea/rol y los vecinos del k-NN."""

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base
from app.infrastructure.db.models._tipos import Cantidad, CreadoEn, valores


def _rango_coherente() -> CheckConstraint:
    return CheckConstraint(
        "(horas_min IS NULL AND horas_max IS NULL) OR "
        "(horas_min IS NOT NULL AND horas_max IS NOT NULL "
        "AND horas_min >= 0 AND horas_max >= 0 "
        "AND horas_min <= horas_max)",
        name="rango_coherente",
    )


class Estimacion(Base):
    """Una por cada vez que se estima. No se pisan: queda el historial.

    - `original`: la que se hizo al cotizar. La definitiva es la que se compara con las horas
      reales al cerrar, para mostrarle el desvío al cliente.
    - `retroactiva`: la misma obra estimada con las reglas de hoy. Es la que usa el k-NN para
      el ratio horas reales ÷ horas por reglas, así todas se comparan con las mismas reglas.
    """

    __tablename__ = "estimacion"
    __table_args__ = (
        valores("metodo", "reglas", "reglas_knn"),
        valores("confianza", "alta", "media", "baja", "por_parametros"),
        CheckConstraint("margen_error_pct >= 0", name="margen_no_negativo"),
        valores("tipo", "original", "retroactiva"),
        CheckConstraint("total_horas >= 0", name="total_no_negativo"),
        CheckConstraint(
            "horas_ajustadas IS NULL OR (horas_ajustadas >= 0 AND motivo_ajuste IS NOT NULL)",
            name="ajuste_con_motivo",
        ),
        _rango_coherente(),
        # Una sola estimación original definitiva por cálculo.
        Index(
            "uq_estimacion_definitiva",
            "calculo_id",
            unique=True,
            postgresql_where=text("es_definitiva AND tipo = 'original'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    calculo_id: Mapped[int] = mapped_column(ForeignKey("calculo.id"), index=True)
    creado_en: Mapped[CreadoEn]
    margen_error_pct: Mapped[Cantidad]
    tipo: Mapped[str] = mapped_column(String(20), default="original")
    es_definitiva: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    version_reglas: Mapped[str] = mapped_column(String(30))  # con qué reglas se calculó
    version_modelo: Mapped[str | None] = mapped_column(String(60))  # k-NN de IA, si se usó
    metodo: Mapped[str] = mapped_column(String(20), default="reglas")
    aviso: Mapped[str | None] = mapped_column(Text)  # por qué no se usó k-NN
    confianza: Mapped[str] = mapped_column(String(20), default="por_parametros")
    horas_min: Mapped[Cantidad | None]
    horas_max: Mapped[Cantidad | None]
    # Suma de las horas del detalle (ajustadas si hay, si no sugeridas). Se guarda por
    # versión. Ej.: "96 h: 60 de oficial y 36 de peón".
    total_horas: Mapped[Cantidad]
    # Ajuste manual del total del cálculo (HU13). No pisa total_horas.
    horas_ajustadas: Mapped[Cantidad | None]
    motivo_ajuste: Mapped[str | None] = mapped_column(Text)

    detalles: Mapped[list["DetalleEstimacion"]] = relationship(
        back_populates="estimacion", cascade="all, delete-orphan"
    )


class DetalleEstimacion(Base):
    """Horas por ítem, tarea y rol. Ej.: "Armado, oficial: 12 h (entre 10 y 14), reglas + k-NN"."""

    __tablename__ = "detalle_estimacion"
    __table_args__ = (
        UniqueConstraint(
            "estimacion_id", "item_id", "tarea_id", "rol_id", name="uq_detalle_item_tarea_rol"
        ),
        CheckConstraint(
            "horas_ajustadas IS NULL OR motivo_ajuste IS NOT NULL",
            name="ajuste_con_motivo",
        ),
        CheckConstraint(
            "horas_reglas >= 0 AND horas_sugeridas >= 0 AND COALESCE(horas_ajustadas, 0) >= 0"
            " AND COALESCE(factor_analogia, 1) > 0",
            name="valores_no_negativos",
        ),
        valores("metodo", "reglas", "reglas_knn"),
        _rango_coherente(),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estimacion_id: Mapped[int] = mapped_column(ForeignKey("estimacion.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id"), index=True)
    tarea_id: Mapped[int] = mapped_column(ForeignKey("tarea.id"))
    rol_id: Mapped[int] = mapped_column(ForeignKey("rol.id"))
    # Regla de tiempo que el Core aplicó. Nula en los detalles anteriores a #17.
    regla_id: Mapped[int | None] = mapped_column(ForeignKey("regla_tiempo.id"))
    # De dónde sale el número: T, Q, C, F y la condición con que el Core hizo la cuenta.
    explicacion: Mapped[dict | None] = mapped_column(JSONB)
    horas_reglas: Mapped[Cantidad]
    factor_analogia: Mapped[Cantidad | None]  # lo devuelve el módulo de IA
    horas_sugeridas: Mapped[Cantidad]
    horas_ajustadas: Mapped[Cantidad | None]
    motivo_ajuste: Mapped[str | None] = mapped_column(Text)
    horas_min: Mapped[Cantidad | None]
    horas_max: Mapped[Cantidad | None]
    metodo: Mapped[str] = mapped_column(String(20), default="reglas")

    estimacion: Mapped[Estimacion] = relationship(back_populates="detalles")


class AjusteHoras(Base):
    """Historial de ajustes manuales (HU13). Sin `detalle_id`, el ajuste es del total."""

    __tablename__ = "ajuste_horas"
    __table_args__ = (
        CheckConstraint("horas_anteriores >= 0 AND horas_nuevas >= 0", name="valores_no_negativos"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estimacion_id: Mapped[int] = mapped_column(ForeignKey("estimacion.id"), index=True)
    detalle_id: Mapped[int | None] = mapped_column(ForeignKey("detalle_estimacion.id"))
    horas_anteriores: Mapped[Cantidad]
    horas_nuevas: Mapped[Cantidad]
    motivo: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[CreadoEn]


class Referencia(Base):
    """Ternaria estimación – ítem estimado – ítem histórico usado como vecino."""

    __tablename__ = "referencia"
    __table_args__ = (
        UniqueConstraint("estimacion_id", "item_id", "posicion", name="uq_referencia_posicion"),
        CheckConstraint("item_id <> item_historico_id", name="no_consigo_mismo"),
        CheckConstraint("posicion > 0", name="posicion_positiva"),
        CheckConstraint("ratio > 0", name="ratio_positivo"),
        # ponytail: sin CHECK de similitud hasta acordar su escala con el equipo de IA (#28).
        # Que el histórico sea de un cálculo `terminado` lo valida el backend (#16).
    )

    estimacion_id: Mapped[int] = mapped_column(ForeignKey("estimacion.id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id"), primary_key=True)
    item_historico_id: Mapped[int] = mapped_column(ForeignKey("item.id"), primary_key=True)
    similitud: Mapped[Cantidad]
    ratio: Mapped[Cantidad]
    posicion: Mapped[int]
