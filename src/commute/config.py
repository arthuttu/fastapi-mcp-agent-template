"""Configuration reading from the .env - file"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env")

    digitransit_api_key: str
    database_url: str = f"sqlite+aiosqlite:///{PROJECT_ROOT / 'database.db'}"


settings = Settings()
