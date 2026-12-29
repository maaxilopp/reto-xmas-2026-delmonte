"""Usuario, cálculo (la obra), ítems, materiales del ítem (LLEVA) y horas reales."""

from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.cedula import CEDULA_REGEX
from app.domain.valores import (
    COMPLEJIDAD,
    PROCESO_SOLDADURA,
    TERCERIZADO,
    TERMINACION,
    TIPO_CORDON,
)
from app.infrastructure.db.base import Base
from app.infrastructure.db.models._tipos import (
    Cantidad,
    CreadoEn,
    lista_de_valores,
    valores,
    valores_opcional,
)


class Usuario(Base):
    """Quien usa el sistema (la oficina). No es el `rol` del taller: acá no hay roles."""

    __tablename__ = "usuario"
    __table_args__ = (CheckConstraint(f"cedula ~ '{CEDULA_REGEX}'", name="cedula_formato"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    # Solo números, sin puntos, guion ni ceros adelante: "01234567" y "1234567" son la misma.
    cedula: Mapped[str] = mapped_column(String(8), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    activo: Mapped[bool] = mapped_column(default=True)
    es_admin: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    debe_cambiar_password: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    token_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    creado_en: Mapped[CreadoEn]


class Calculo(Base):
    """Cada obra es un cálculo. Solo los `terminado` sirven para comparar con k-NN."""

    __tablename__ = "calculo"
    __table_args__ = (
        valores("estado", "en_cotizacion", "aprobado", "en_curso", "terminado", "rechazado"),
        valores("origen", "manual", "importado"),
        CheckConstraint("distancia_km >= 0", name="distancia_no_negativa"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    referencia: Mapped[str | None] = mapped_column(String(60))
    fecha: Mapped[date]
    estado: Mapped[str] = mapped_column(String(20), default="en_cotizacion", index=True)
    origen: Mapped[str] = mapped_column(String(20), default="manual")
    distancia_km: Mapped[Cantidad | None]  # la usa la regla de traslado
    creado_en: Mapped[CreadoEn]
    # total_horas no se guarda acá: es derivado (está en la estimación definitiva).

    items: Mapped[list["Item"]] = relationship(
        back_populates="calculo", cascade="all, delete-orphan"
    )


class Item(Base):
    """Cada cosa que se fabrica. `id` es la clave técnica (la usan estimaciones y referencias);
    `nro_item` es su número dentro del cálculo, el que se ve y va en la ruta."""

    __tablename__ = "item"
    __table_args__ = (
        UniqueConstraint("calculo_id", "nro_item", name="uq_item_calculo_nro"),
        valores("complejidad", *COMPLEJIDAD),
        valores_opcional("proceso_soldadura", PROCESO_SOLDADURA),
        valores_opcional("tipo_cordon", TIPO_CORDON),
        valores_opcional("terminacion", TERMINACION),
        lista_de_valores("tercerizado", TERCERIZADO),
        CheckConstraint("jsonb_typeof(caracteristicas) = 'object'", name="caracteristicas_objeto"),
        CheckConstraint("cantidad > 0", name="cantidad_positiva"),
        CheckConstraint("nro_item > 0", name="nro_item_positivo"),
        CheckConstraint(
            "COALESCE(ancho_m, 0) >= 0"
            " AND COALESCE(alto_m, 0) >= 0 AND COALESCE(altura_colocacion_m, 0) >= 0"
            " AND COALESCE(peso_kg, 0) >= 0 AND COALESCE(metros_perfil, 0) >= 0"
            " AND COALESCE(cantidad_barras, 0) >= 0 AND COALESCE(m2_chapa, 0) >= 0"
            " AND COALESCE(superficie_m2, 0) >= 0 AND COALESCE(n_cortes, 0) >= 0"
            " AND COALESCE(perforaciones, 0) >= 0 AND COALESCE(uniones, 0) >= 0"
            " AND COALESCE(metros_soldadura, 0) >= 0 AND COALESCE(cant_herrajes, 0) >= 0"
            " AND COALESCE(anclajes, 0) >= 0",
            name="datos_no_negativos",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    calculo_id: Mapped[int] = mapped_column(ForeignKey("calculo.id"), index=True)
    nro_item: Mapped[int]
    tipo_trabajo_id: Mapped[int] = mapped_column(ForeignKey("tipo_trabajo.id"), index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    cantidad: Mapped[int] = mapped_column(default=1)
    # Preguntas cortas comunes a todos los tipos
    ancho_m: Mapped[Cantidad | None]
    alto_m: Mapped[Cantidad | None]
    complejidad: Mapped[str] = mapped_column(String(20), default="intermedio")
    proceso_soldadura: Mapped[str | None] = mapped_column(String(20))
    tipo_cordon: Mapped[str | None] = mapped_column(String(20))
    terminacion: Mapped[str | None] = mapped_column(String(30))
    tercerizado: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), default=list, server_default=text("'{}'")
    )
    # Preguntas propias del tipo (ver CARACTERISTICAS_POR_TIPO), ej. escalera:
    # {"escalones": 18, "descansos": 1, "tipo_zanca": "pnc"}. Las valida el schema.
    caracteristicas: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    lleva_colocacion: Mapped[bool] = mapped_column(default=False)
    altura_colocacion_m: Mapped[Cantidad | None]
    # Hechos que usan las reglas y el k-NN. Se GUARDAN (no se derivan): las obras viejas
    # sin lista de materiales los cargan a mano, y no cambian si cambia el catálogo.
    peso_kg: Mapped[Cantidad | None]
    metros_perfil: Mapped[Cantidad | None]
    cantidad_barras: Mapped[int | None]
    m2_chapa: Mapped[Cantidad | None]
    superficie_m2: Mapped[Cantidad | None]  # para pintura
    n_cortes: Mapped[int | None]  # el corte demora menos si el caño es hueco
    perforaciones: Mapped[int | None]
    uniones: Mapped[int | None]  # puntos de unión: más uniones, más complejidad
    metros_soldadura: Mapped[Cantidad | None]  # sale del CAD
    cant_herrajes: Mapped[int | None]
    # Herrajes del ítem por subfamilia del material: {"cierre": 2, "movimiento": 4}. Se deriva
    # de los materiales; `cant_herrajes` es su total.
    herrajes_por_subfamilia: Mapped[dict[str, int]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # True si `uniones` las cargó una persona: los materiales ya no las recalculan.
    uniones_manual: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    anclajes: Mapped[int | None]
    # Si se registraron las horas de todas las etapas. Una obra "sin pintar" tiene el total
    # corto: el k-NN no la usa.
    registro_completo: Mapped[bool] = mapped_column(default=False, server_default=text("false"))

    calculo: Mapped[Calculo] = relationship(back_populates="items")
    materiales: Mapped[list["Lleva"]] = relationship(cascade="all, delete-orphan")
    registros_horas: Mapped[list["RegistroHoras"]] = relationship(cascade="all, delete-orphan")


class Lleva(Base):
    """Materiales del ítem (N:M). Solo la cantidad: sin precios."""

    __tablename__ = "lleva"
    __table_args__ = (CheckConstraint("cantidad > 0", name="cantidad_positiva"),)

    item_id: Mapped[int] = mapped_column(ForeignKey("item.id"), primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("material.id"), primary_key=True)
    cantidad: Mapped[Cantidad]


class RegistroHoras(Base):
    """Horas reales del cuaderno (débil de Ítem). Tarea y rol opcionales: a veces solo hay total."""

    __tablename__ = "registro_horas"
    __table_args__ = (
        valores("fuente", "manual", "audio"),
        CheckConstraint("horas > 0", name="horas_positivas"),
        CheckConstraint("nro_registro > 0", name="nro_registro_positivo"),
    )

    item_id: Mapped[int] = mapped_column(ForeignKey("item.id"), primary_key=True)
    nro_registro: Mapped[int] = mapped_column(primary_key=True)
    tarea_id: Mapped[int | None] = mapped_column(ForeignKey("tarea.id"))
    rol_id: Mapped[int | None] = mapped_column(ForeignKey("rol.id"))
    horas: Mapped[Cantidad]
    fecha: Mapped[date]
    fuente: Mapped[str] = mapped_column(String(20), default="manual")
    # True: anotado en el cuaderno ("4 h soldando el martes"). False: estimado a posteriori
    # ("colocación ≈ 6 h", sacado de los pesos del presupuesto).
    es_medido: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    registrado_en: Mapped[CreadoEn]
    notas: Mapped[str | None] = mapped_column(Text)
