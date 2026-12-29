"""Archivos del bucket y su procesamiento en segundo plano (audio, planos)."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base
from app.infrastructure.db.models._tipos import CreadoEn, valores


class Archivo(Base):
    __tablename__ = "archivo"
    __table_args__ = (valores("categoria", "adjunto", "foto_obra"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    calculo_id: Mapped[int | None] = mapped_column(ForeignKey("calculo.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))  # foto, plano, audio, otro
    categoria: Mapped[str] = mapped_column(String(20), default="adjunto", server_default="adjunto")
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    nombre_original: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    tamano_bytes: Mapped[int] = mapped_column(BigInteger)
    subido_en: Mapped[CreadoEn]


class Procesamiento(Base):
    """Transcripción revisable; nada llega a horas reales sin confirmación explícita."""

    __tablename__ = "procesamiento"
    __table_args__ = (valores("estado", "pendiente", "procesando", "listo", "error", "confirmado"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    calculo_id: Mapped[int | None] = mapped_column(ForeignKey("calculo.id"), index=True)
    archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(30))  # transcripcion_audio, plano…
    estado: Mapped[str] = mapped_column(String(20), default="pendiente")
    resultado: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[CreadoEn]
    terminado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
