"""Configuration reading from the .env - file"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # extra="ignore": .env also holds POSTGRES_* for docker-compose, which Settings doesn't use.
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    digitransit_api_key: str
    # Optional for now. Used by the M5 agent, not by the current app.
    groq_api_key: str | None = None
    model: str = "groq:openai/gpt-oss-120b"
    # Required. Example: postgresql+psycopg://user:pass@localhost:5432/commute
    database_url: str
    # Bearer token that clients must send to /mcp. Unset means /mcp is open (local dev only).
    mcp_auth_token: str | None = None
    # Caps for one agent run, so a looping model cannot call tools without limit.
    agent_max_tool_calls: int = 10
    agent_max_requests: int = 20


settings = Settings()
