import logging
import secrets

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Delmonte - Sistema experto de mano de obra"
    database_url: str = "postgresql+psycopg://delmonte:delmonte@localhost:5432/delmonte"
    horas_por_jornada: int = 9
    modulo_determinista_url: str = "http://localhost:8001"
    modulo_ia_url: str = ""  # vacía: el k-NN no se usa y la estimación sale solo por reglas
    # Bucket S3. Las credenciales y el endpoint (AWS_*) los lee boto3 solo del entorno;
    # estos dos no: hay que pasarlos al cliente (path style va en botocore.config.Config).
    s3_bucket: str = "reto-xmas-2026-delmonte"
    s3_force_path_style: bool = True

    # Firma de los tokens de sesión. Sin valor, se genera una al azar en cada arranque.
    jwt_secreto: str = Field(default="", validate_default=True)
    jwt_acceso_horas: int = Field(default=12, gt=0)
    jwt_refresh_dias: int = Field(default=7, gt=0)

    almacenamiento_proveedor: str = "bucket_local"
    almacenamiento_ruta_base: str = "./storage_bucket"
    almacenamiento_firma_secreto: str = Field(min_length=16)
    almacenamiento_url_ttl_segundos: int = 300
    almacenamiento_max_bytes: int = 25 * 1024 * 1024  # 25 MB
    almacenamiento_mime_permitidos: list[str] = [
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/heic",
        "image/heif",
        "application/pdf",
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
        "audio/ogg",
        "audio/mp4",
        "audio/x-m4a",
        "audio/aac",
        "audio/webm",
        "image/vnd.dwg",
        "image/vnd.dxf",
        "application/acad",
        "application/x-acad",
        "application/autocad_dwg",
        "application/dwg",
        "application/x-dwg",
        "application/dxf",
        "application/x-dxf",
    ]

    @field_validator("jwt_secreto")
    @classmethod
    def _secreto_seguro(cls, valor: str) -> str:
        if not valor:
            # ponytail: sirve con un solo proceso; con varios hay que definir JWT_SECRETO.
            logging.getLogger(__name__).warning(
                "JWT_SECRETO sin definir: las sesiones se cierran cada vez que se reinicia la API"
            )
            return secrets.token_urlsafe(48)
        if len(valor) < 32:
            raise ValueError("JWT_SECRETO tiene que tener al menos 32 caracteres")
        return valor


settings = Settings()
