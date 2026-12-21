"""Configuration reading from the .env - file"""

from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "groq:openai/gpt-oss-120b"


class Settings(BaseSettings):
    # extra="ignore": .env also holds POSTGRES_* for docker-compose, which Settings doesn't use.
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    digitransit_api_key: str
    # Optional. Only the agent (make run-agent) needs it; the API does not use it.
    groq_api_key: str | None = None
    model: str = DEFAULT_MODEL
    # Required. Example: postgresql+psycopg://user:pass@localhost:5432/commute
    database_url: str
    # One bearer token for the REST API and /mcp. Unset or empty means open (local development only).
    # MCP_AUTH_TOKEN is still read, so existing .env files keep working.
    auth_token: str | None = Field(
        default=None, validation_alias=AliasChoices("AUTH_TOKEN", "MCP_AUTH_TOKEN")
    )
    # When true, the app refuses to start without AUTH_TOKEN. Compose sets this for the API.
    auth_required: bool = False
    # Caps for one agent run, so a looping model cannot call tools without limit.
    agent_max_tool_calls: int = 10
    agent_max_requests: int = 20

    @field_validator("model", mode="before")
    @classmethod
    def _blank_model_means_default(cls, value: str | None) -> str:
        return value or DEFAULT_MODEL

    @field_validator("auth_token", "groq_api_key")
    @classmethod
    def _empty_means_unset(cls, value: str | None) -> str | None:
        return value or None


settings = Settings()
