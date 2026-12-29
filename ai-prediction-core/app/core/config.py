from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Delmonte - Módulo IA"
    # La pisa DATABASE_URL: en local del .env (ver .env.example), en el servidor del Secret de k8s.
    # Por defecto, la base local del docker-compose del backend.
    database_url: str = "postgresql+psycopg://delmonte:delmonte@localhost:5432/delmonte"


settings = Settings()
