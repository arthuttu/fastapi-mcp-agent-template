"""Shared pytest fixtures for the client tests."""

import json
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Final

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from tenacity import stop_after_attempt

from commute.clients.upstream import request_json
from commute.db.db import create_db_and_tables, create_engine, create_session_factory
from commute.weather_cache import _cache as weather_cache_store

# commute.config builds Settings() at import time, and digitransit_api_key is required.
# setdefault keeps a real key from the environment or .env if one is present.
os.environ.setdefault("DIGITRANSIT_API_KEY", "test-key")

FIXTURES_DIR: Final[Path] = Path(__file__).parent / "fixtures"


def _load_json(name: str) -> dict[str, Any]:
    with (FIXTURES_DIR / name).open(encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def digitransit_response() -> dict[str, Any]:
    """Full Digitransit response body for Leppävaaran asema. Fresh copy per test."""
    return _load_json("digitransit_leppavaara.json")


@pytest.fixture
def open_meteo_response() -> dict[str, Any]:
    """Open-Meteo response body for Espoo, weather_code 71. Fresh copy per test."""
    return _load_json("open_meteo_espoo.json")


@pytest_asyncio.fixture(name="async_client")
async def async_client_impl() -> AsyncIterator[httpx.AsyncClient]:
    """Create and return a client"""
    async with httpx.AsyncClient() as client:
        yield client


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture(autouse=True)
def disable_retry_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip tenacity's backoff so retry tests run instantly."""
    # tenacity attaches .retry at runtime; ty does not see it on the decorated function.
    monkeypatch.setattr(request_json.retry, "sleep", _no_sleep)  # ty: ignore[missing-attribute]


@pytest.fixture(name="limit_attempts")
def limit_attempts_impl(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    """Return a setter that caps the number of retry attempts for one test."""

    def _limit(attempts: int) -> None:
        monkeypatch.setattr(
            request_json.retry,  # ty: ignore[missing-attribute]
            "stop",
            stop_after_attempt(attempts),
        )

    return _limit


@pytest.fixture(autouse=True)
def clear_weather_cache() -> None:
    """Empty the module-level weather cache so tests don't share results."""
    weather_cache_store.clear()


MEMORY_URL: Final[str] = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(name="memory_url")
def memory_url_impl() -> str:
    """Database URL for an in-memory SQLite database."""
    return MEMORY_URL


@pytest_asyncio.fixture(name="engine")
async def engine_impl() -> AsyncIterator[AsyncEngine]:
    """Create and return an in-memory database engine for the test."""
    db_engine = create_engine(MEMORY_URL)
    await create_db_and_tables(db_engine)
    yield db_engine
    await db_engine.dispose()


@pytest_asyncio.fixture(name="session")
async def session_impl(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Create and return a session for the test."""
    factory = create_session_factory(engine)
    async with factory() as session:
        yield session
