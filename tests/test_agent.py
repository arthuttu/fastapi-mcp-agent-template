"""Agent tests. The model is a local FunctionModel and the MCP server runs in-process,
so no Groq key or network access is needed."""

import asyncio
import re
import socket
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
import uvicorn
from pydantic_ai import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from commute import services
from commute.agent import create_agent
from commute.db.db import create_db_and_tables, create_engine, create_session_factory
from commute.domain.models import Departure
from commute.errors import UpstreamUnavailable
from commute.main import create_app
from commute.timezones import HELSINKI


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(name="departures_stub")
def departures_stub_impl(request):
    return request.param


async def _failing_departures(*_: object, **__: object) -> None:
    raise UpstreamUnavailable("Digitransit is unavailable")


async def _empty_departures(*_: object, **__: object) -> list[Departure]:
    resp: list[Departure] = []
    return resp


async def _succeeding_departures(*_: object, **__: object) -> list[Departure]:
    return [
        Departure(
            line="15",
            headsign="Itäkeskus (M) via Pitäjänmäki",
            scheduled=datetime(
                2026, 12, 14, 12, 58, tzinfo=ZoneInfo("Europe/Helsinki")
            ),
            realtime=datetime(
                2026, 12, 14, 12, 58, 13, tzinfo=ZoneInfo("Europe/Helsinki")
            ),
            delay_s=13,
            realtime_confirmed=True,
        ),
    ]


@pytest_asyncio.fixture(name="mcp_url")
async def mcp_url_impl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, departures_stub
) -> AsyncIterator[str]:
    """Serve the app on a free port, with departures supplied by the test's stub."""
    monkeypatch.setattr(services, "fetch_departures", departures_stub)
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'agent_test.db'}"

    engine = create_engine(db_url)
    await create_db_and_tables(engine)
    async with create_session_factory(engine)() as session:
        await services.save_location(session, "home", 60.2, 24.8, "HSL:1")
    await engine.dispose()

    app = create_app(db_url)
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    serve_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}/mcp/"
    finally:
        server.should_exit = True
        await serve_task


def _departures_tool_return(messages: list[ModelMessage]) -> ToolReturnPart:
    """Return the get_live_departures result the model received from the tool."""
    returns = [
        part
        for message in messages
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == "get_live_departures"
    ]
    assert len(returns) == 1, f"expected one departures result, got {len(returns)}"
    return returns[0]


def assert_agent_instructions_contain_current_time(agent_info: AgentInfo):
    match = re.search(
        r"The current time is (\d{2}:\d{2})", agent_info.instructions or ""
    )
    assert match, "agent instructions do not contain the current time"
    now = datetime.now(HELSINKI)
    # Allow the minute to have just rolled over during the run.
    allowed = {
        now.strftime("%H:%M"),
        (now - timedelta(minutes=1)).strftime("%H:%M"),
    }
    assert match[1] in allowed, f"instruction time {match[1]} is not the current time"


def _script_model(messages: list[ModelMessage], agent_info: AgentInfo) -> ModelResponse:
    """Call get_live_departures first. Then answer with the tool's returned content.

    Echoing the content means the final output shows exactly what the tool returned,
    so the tests can tell a correct result from a wrong or missing one.
    """
    last_request = messages[-1]
    tool_returns = [
        part for part in last_request.parts if isinstance(part, ToolReturnPart)
    ]
    assert_agent_instructions_contain_current_time(agent_info)
    if tool_returns:
        return ModelResponse(parts=[TextPart(str(tool_returns[-1].content))])
    return ModelResponse(
        parts=[
            ToolCallPart(
                tool_name="get_live_departures",
                args={"place_alias": "home", "count": 3},
            )
        ]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("departures_stub", [_succeeding_departures], indirect=True)
async def test_success_use_of_the_tools(mcp_url: str) -> None:
    agent = create_agent(model=FunctionModel(_script_model), mcp_url=mcp_url)
    async with agent:
        result = await agent.run("When is my next departure from home?")
    assert "Itäkeskus (M) via Pitäjänmäki" in result.output
    assert "15" in result.output


@pytest.mark.asyncio
@pytest.mark.parametrize("departures_stub", [_empty_departures], indirect=True)
async def test_departures_tool_returns_empty_list(mcp_url: str) -> None:
    agent = create_agent(model=FunctionModel(_script_model), mcp_url=mcp_url)
    async with agent:
        result = await agent.run("When is my next departure from home?")
    tool_return = _departures_tool_return(result.all_messages())
    assert tool_return.outcome == "success"
    assert tool_return.content == []


@pytest.mark.asyncio
@pytest.mark.parametrize("departures_stub", [_failing_departures], indirect=True)
async def test_departures_tool_invocation_fails(mcp_url: str) -> None:
    agent = create_agent(model=FunctionModel(_script_model), mcp_url=mcp_url)
    async with agent:
        result = await agent.run("When is my next departure from home?")
    tool_return = _departures_tool_return(result.all_messages())
    assert tool_return.outcome == "failed"
    assert "Digitransit is unavailable" in str(tool_return.content)
