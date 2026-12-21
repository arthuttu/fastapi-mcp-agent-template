"""Shared pytest fixtures for the client tests."""

import json
import os
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any, Final

import httpx
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from pydantic_ai import models
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession
from tenacity import stop_after_attempt
from testcontainers.community.postgres import PostgresContainer

from commute.clients.upstream import request_json

# commute.config builds Settings() at import time, and both values are required.
# setdefault keeps real values from the environment or .env if they are present.
os.environ.setdefault("DIGITRANSIT_API_KEY", "test-key")
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://placeholder@localhost:5432/placeholder"
)
from commute.config import settings
from commute.db.db import create_engine
from commute.weather_cache import _cache as weather_cache_store

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[1]

FIXTURES_DIR: Final[Path] = Path(__file__).parent / "fixtures"


# A fixed token for every test, so results never depend on the developer's .env.
TEST_AUTH_TOKEN: Final[str] = "test-auth-token"


@pytest.fixture(autouse=True)
def set_auth_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every test app the same token, and restore the setting afterwards."""
    monkeypatch.setattr(settings, "auth_token", TEST_AUTH_TOKEN)


@pytest.fixture(autouse=True)
def block_real_model_requests() -> Iterator[None]:
    """Fail any test that reaches a real LLM provider, so tests never spend API credits.

    Agent tests pass a FunctionModel instead. A test that forgets and uses a real model
    fails here, rather than calling the provider and billing the run.
    """
    with models.override_allow_model_requests(False):
        yield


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


POSTGRES_IMAGE: Final[str] = "postgres:19"


@pytest.fixture(scope="session", name="database_url")
def database_url_impl() -> Iterator[str]:
    """URL of a PostgreSQL database for the test run.

    Uses TEST_DATABASE_URL when it is set, for example a docker-compose service or
    CI service container. Otherwise starts a throwaway PostgreSQL container with
    testcontainers, which needs a running Docker daemon.
    """
    override = os.environ.get("TEST_DATABASE_URL")
    if override:
        yield override
        return
    # The database name must contain 'test', which clean_db checks before truncating.
    with PostgresContainer(
        POSTGRES_IMAGE, driver="psycopg", dbname="commute_test"
    ) as postgres:
        yield postgres.get_connection_url()


@pytest.fixture(scope="session", name="migrated_database_url")
def migrated_database_url_impl(database_url: str) -> str:
    """Bring the test database to the Alembic head, once per test run.

    Tests run the real migrations rather than create_all, so the schema under test
    is the one production gets. Alembic's env.py reads settings.database_url, so it
    is pointed at the test database for this run and restored afterwards.
    """
    previous = settings.database_url
    object.__setattr__(settings, "database_url", database_url)
    try:
        command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")
    finally:
        object.__setattr__(settings, "database_url", previous)
    return database_url


@pytest_asyncio.fixture(name="engine")
async def engine_impl(migrated_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Engine for one test. NullPool means no connection outlives the test's event loop."""
    db_engine = create_engine(migrated_database_url, poolclass=NullPool)
    yield db_engine
    await db_engine.dispose()


@pytest_asyncio.fixture(name="session")
async def session_impl(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session whose work is rolled back after the test.

    The session is bound to a connection inside an outer transaction. Its commits become
    savepoints, so code under test can commit freely, and the outer rollback undoes it all.
    """
    async with engine.connect() as connection:
        outer = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest_asyncio.fixture(name="clean_db")
async def clean_db_impl(engine: AsyncEngine) -> AsyncIterator[None]:
    """Empty every application table after the test, for tests that commit for real.

    Tests that run the app in another task or process commit data that a rollback
    cannot reach, so they truncate instead. Refuses to run unless the database name
    contains 'test', so it can never wipe a development database.
    """
    database_name = engine.url.database or ""
    if "test" not in database_name.lower():
        raise RuntimeError(
            f"Refusing to truncate database {database_name!r}: its name has no 'test'."
        )
    yield
    tables = ", ".join(
        f'"{table.name}"'
        for table in SQLModel.metadata.sorted_tables
        if table.name != "alembic_version"
    )
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
