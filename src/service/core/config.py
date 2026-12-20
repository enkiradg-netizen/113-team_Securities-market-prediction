from pathlib import Path

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Общий .env также содержит настройки скачивания рыночных данных.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    database_url: SecretStr | None = None
    jwt_secret: SecretStr | None = None
    jwt_expire_minutes: PositiveInt = 60
    model_dir: Path = Path("artifacts")


def get_settings() -> Settings:
    return Settings()
