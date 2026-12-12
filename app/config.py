from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://buildings:buildings@localhost:5432/buildings"
    building_data_path: str = "building_data(1).json"
    lock_timeout: str = "2s"
    statement_timeout: str = "10s"
    admin_username: str = "admin"
    admin_password: str = ""
    jwt_secret: str = ""
    access_token_ttl_seconds: int = 900

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
