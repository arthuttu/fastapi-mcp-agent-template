"""MCP endpoint tests. The app runs under uvicorn, and the SDK client connects over HTTP."""

import asyncio
import socket
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from http import HTTPStatus
from typing import Any, Final

import httpx
import httpx2
import pytest
import pytest_asyncio
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.pool import NullPool

from commute import services
from commute.config import settings
from commute.db.db import create_engine, create_session_factory
from commute.domain.models import Departure, Weather
from commute.errors import StopNotFound
from commute.main import create_app
from commute.timezones import HELSINKI

HOME: Final[dict[str, str | float]] = {
    "alias": "home",
    "lat": 60.2,
    "lon": 24.8,
    "stop_id": "HSL:1",
}
WEATHER: Final[Weather] = Weather(
    temp_c=-5.7, precip_mm=0.0, wind_ms=4.0, description="slight snow"
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@asynccontextmanager
async def _authed_session(url: str) -> AsyncGenerator[ClientSession]:
    """Open an MCP session that sends the bearer token, the way the agent does.

    The high-level Client takes only a URL, so it cannot send headers. Passing an httpx client
    to streamable_http_client is the supported way to add the Authorization header.
    """
    headers = {"Authorization": f"Bearer {settings.auth_token}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=10) as http_client,
        streamable_http_client(url, http_client=http_client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


@pytest.fixture(name="db_url")
def db_url_impl(migrated_database_url: str) -> str:
    """The test PostgreSQL URL. The server and the test helper share this one database."""
    return migrated_database_url


@pytest_asyncio.fixture(name="mcp_url")
async def mcp_url_impl(
    db_url: str, clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[str]:
    """Serve the app on a free local port and return the MCP endpoint URL."""
    # Stub the upstream fetch so tests never reach the network. The real services
    # still run, so alias lookup and LocationNotFound behave as in production.
    monkeypatch.setattr(services, "fetch_weather", _fake_weather)
    monkeypatch.setattr(services, "fetch_departures", _fake_departures)

    app = create_app(db_url)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    serve_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        # Trailing slash: a POST to /mcp is redirected to /mcp/ before the auth check runs.
        yield f"http://127.0.0.1:{port}/mcp/"
    finally:
        server.should_exit = True
        await serve_task


async def _fake_weather(*_: Any, **__: Any) -> Weather:
    """Stand-in for fetch_weather. Accepts any arguments, returns fixed weather."""
    return WEATHER


async def _fake_departures(*_: Any, **__: Any) -> list[Departure]:
    """Stand-in for fetch_departures. Accepts any arguments, returns three fixed departures."""
    return [
        Departure(
            line="15",
            headsign="Itäkeskus",
            scheduled=datetime(2026, 12, 16, 12, 58, tzinfo=HELSINKI),
            realtime=datetime(2026, 12, 16, 12, 58, 13, tzinfo=HELSINKI),
            delay_s=13,
            realtime_confirmed=True,
        )
        for _ in range(3)
    ]


@pytest.mark.asyncio
async def test_mcp_rejects_a_connection_without_the_bearer_token(mcp_url: str) -> None:
    """Without the Authorization header, the server answers 401 and the session never starts."""
    async with httpx.AsyncClient(timeout=10) as http_client:
        resp = await http_client.post(
            mcp_url,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
    assert resp.status_code == HTTPStatus.UNAUTHORIZED


@pytest.mark.asyncio
async def test_mcp_lists_the_three_tools(mcp_url: str) -> None:
    async with _authed_session(mcp_url) as client:
        tools = await client.list_tools()
    names = sorted(tool.name for tool in tools.tools)
    assert names == ["get_commute_weather", "get_live_departures", "list_saved_places"]


@pytest.mark.asyncio
async def test_list_saved_places_returns_saved_locations(
    mcp_url: str, db_url: str
) -> None:
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool("list_saved_places", {})
    assert result.is_error is False
    assert "home" in str(result.structured_content)


@pytest.mark.asyncio
async def test_weather_tool_returns_weather_for_saved_alias(
    mcp_url: str, db_url: str, caplog
) -> None:
    caplog.set_level("INFO")
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool("get_commute_weather", {"place_alias": "home"})
    assert result.is_error is False
    assert result.structured_content == WEATHER.model_dump()
    assert "get_commute_weather for home took" in caplog.text


@pytest.mark.asyncio
async def test_weather_tool_unknown_alias_is_an_error(
    mcp_url: str, db_url: str
) -> None:
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool("get_commute_weather", {"place_alias": "work"})
    assert result.is_error is True
    assert "home" in str(result.content)


@pytest.mark.asyncio
async def test_departures_tool_returns_departures_for_saved_alias(
    mcp_url: str, db_url: str, caplog
) -> None:
    caplog.set_level("INFO")
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool(
            "get_live_departures", {"place_alias": "home", "count": 3}
        )
    assert result.is_error is False
    departures = result.structured_content["result"]
    assert len(departures) == 3
    assert all(isinstance(dep, dict) for dep in departures)
    assert "get_live_departures for home took" in caplog.text


@pytest.mark.asyncio
async def test_departures_tool_unknown_alias_is_an_error(
    mcp_url: str, db_url: str
) -> None:
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool(
            "get_live_departures", {"place_alias": "work", "count": 3}
        )
    assert result.is_error is True
    assert "home" in str(result.content)


@pytest.mark.asyncio
async def test_departures_tool_unknown_stop_is_an_error(
    mcp_url: str, db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A saved place whose stop ID does not exist returns a tool error, not a crash."""

    async def _missing_stop(*_: Any, **__: Any) -> list[Departure]:
        raise StopNotFound("HSL:1")

    monkeypatch.setattr(services, "fetch_departures", _missing_stop)
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool(
            "get_live_departures", {"place_alias": "home", "count": 3}
        )
    assert result.is_error is True
    assert "not found" in str(result.content)


@pytest.mark.asyncio
async def test_tool_rejects_an_alias_longer_than_the_limit(
    mcp_url: str, db_url: str
) -> None:
    """The MCP alias limit matches the REST API's, so an over-long alias never reaches the DB."""
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool(
            "get_commute_weather", {"place_alias": "a" * 51}
        )
    assert result.is_error is True
    assert "at most 50" in str(result.content)


@pytest.mark.parametrize(
    "count, error_message",
    [
        (0, " Input should be greater than or equal to 1"),
        (11, " Input should be less than or equal to 10"),
    ],
    ids=["too low", "too high"],
)
@pytest.mark.asyncio
async def test_departures_tool_count_bounds(
    count: int, error_message: str, mcp_url: str, db_url: str
) -> None:
    await _save_home(db_url)
    async with _authed_session(mcp_url) as client:
        result = await client.call_tool(
            "get_live_departures", {"place_alias": "home", "count": count}
        )
    assert result.is_error is True
    assert error_message in str(result.content)


async def _save_home(db_url: str) -> None:
    """Save the HOME location through the services layer, in the shared test database."""
    engine = create_engine(db_url, poolclass=NullPool)
    factory = create_session_factory(engine)
    async with factory() as session:
        await services.save_location(
            session,
            str(HOME["alias"]),
            float(HOME["lat"]),
            float(HOME["lon"]),
            str(HOME["stop_id"]),
        )
    await engine.dispose()
