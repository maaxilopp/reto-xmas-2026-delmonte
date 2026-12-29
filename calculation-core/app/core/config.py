from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Delmonte - Módulo determinista"
    database_url: str = "postgresql+psycopg://delmonte:delmonte@localhost:5432/delmonte"
    margen_error_pct_default: float = 10.0
    # Mismo secreto que el backend. Vacío = endpoints protegidos responden 503.
    jwt_secreto: str = ""


settings = Settings()
