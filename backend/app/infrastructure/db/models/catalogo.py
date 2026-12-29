"""Catálogo y base de conocimiento: tipos de trabajo, materiales, tareas, roles y reglas."""

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.valores import CONDICION_REGEX, RUBROS
from app.infrastructure.db.base import Base
from app.infrastructure.db.models._tipos import Cantidad, valores


class TipoTrabajo(Base):
    __tablename__ = "tipo_trabajo"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)  # porton, escalera…
    nombre: Mapped[str] = mapped_column(String(80), unique=True)
    activo: Mapped[bool] = mapped_column(default=True)
    subcategorias: Mapped[list["Subcategoria"]] = relationship(
        primaryjoin="and_(TipoTrabajo.id == Subcategoria.tipo_trabajo_id, Subcategoria.activo)",
        order_by="Subcategoria.nombre",
        viewonly=True,
    )


class Subcategoria(Base):
    """Variante de un tipo de trabajo (portón → corredizo, batiente…)."""

    __tablename__ = "subcategoria"
    __table_args__ = (
        Index("uq_subcategoria_tipo_nombre", "tipo_trabajo_id", func.lower("nombre"), unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo_trabajo_id: Mapped[int] = mapped_column(ForeignKey("tipo_trabajo.id", ondelete="CASCADE"))
    nombre: Mapped[str] = mapped_column(String(80))
    activo: Mapped[bool] = mapped_column(default=True)


class Material(Base):
    """Catálogo del cliente.

    `precio` en pesos uruguayos por `unidad` (barra, unidad, m² o kg), nulo si falta.

    Reemplaza la decisión D7 (materiales sin precio). No entra en las estimaciones de horas.
    """

    __tablename__ = "material"
    __table_args__ = (CheckConstraint("precio >= 0", name="precio"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    familia: Mapped[str] = mapped_column(String(40), index=True)  # perfil, chapa, herraje…
    subfamilia: Mapped[str | None] = mapped_column(String(40))
    unidad: Mapped[str] = mapped_column(String(20))  # barra, unidad, m², kg
    largo_barra_m: Mapped[Cantidad | None]
    peso_kg_m: Mapped[Cantidad | None]
    hueco: Mapped[bool | None]  # caño hueco o macizo: cambia el tiempo de corte
    precio: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))  # pesos por `unidad`
    activo: Mapped[bool] = mapped_column(default=True)


class Tarea(Base):
    __tablename__ = "tarea"
    __table_args__ = (valores("rubro", *RUBROS),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(60), unique=True)  # corte, soldadura, pintura…
    rubro: Mapped[str] = mapped_column(String(20))
    activa: Mapped[bool] = mapped_column(default=True)

    reglas: Mapped[list["ReglaTiempo"]] = relationship(back_populates="tarea")


class Rol(Base):
    """Categoría de personal: oficial, medio oficial, peón."""

    __tablename__ = "rol"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(40), unique=True)
    activo: Mapped[bool] = mapped_column(default=True)


class ReglaTiempo(Base):
    """H = (preparación + Q · minutos por unidad) · F, por rol. La cuenta es del determinista."""

    __tablename__ = "regla_tiempo"
    __table_args__ = (
        CheckConstraint(
            "preparacion_min >= 0 AND min_oficial >= 0"
            " AND min_medio_oficial >= 0 AND min_peon >= 0",
            name="minutos_no_negativos",
        ),
        CheckConstraint(
            f"condicion IS NULL OR condicion ~ '{CONDICION_REGEX}'", name="condicion_formato"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tarea_id: Mapped[int] = mapped_column(ForeignKey("tarea.id"), index=True)
    se_cuenta_por: Mapped[str] = mapped_column(String(30))  # uniones, metros, m2, piezas, km…
    # Formato fijo (ver CONDICION_REGEX): "tipo_trabajo=porton; proceso_soldadura=mig|tig"
    condicion: Mapped[str | None] = mapped_column(Text)
    preparacion_min: Mapped[Cantidad] = mapped_column(default=Decimal(0))
    min_oficial: Mapped[Cantidad] = mapped_column(default=Decimal(0))
    min_medio_oficial: Mapped[Cantidad] = mapped_column(default=Decimal(0))
    min_peon: Mapped[Cantidad] = mapped_column(default=Decimal(0))
    activa: Mapped[bool] = mapped_column(default=True)
    estado_medicion: Mapped[str] = mapped_column(String(30), default="a validar")

    tarea: Mapped[Tarea] = relationship(back_populates="reglas")


class Parametro(Base):
    """Configuración global: margen_error_pct, horas_por_jornal, knn_minimo_vecinos…"""

    __tablename__ = "parametro"

    clave: Mapped[str] = mapped_column(String(60), primary_key=True)
    valor: Mapped[str] = mapped_column(String(200))
    descripcion: Mapped[str | None] = mapped_column(Text)
