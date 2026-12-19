"""Tests for the bearer-token check on /mcp and the per-run caps on the agent.

No real model is used. The caps test uses a FunctionModel that calls a tool forever,
and the auth tests call the ASGI middleware directly.
"""

from collections.abc import MutableMapping
from typing import Any

import pytest
from pydantic_ai import ModelResponse, ToolCallPart
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from commute.agent import run_capped
from commute.auth import BearerAuthMiddleware

TOKEN = "test-token-value"


async def _ok_app(scope: MutableMapping[str, Any], receive: Any, send: Any) -> None:
    """Stand-in for the MCP app. Reached only when the middleware lets a request through."""
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


async def _run_request(headers: list[tuple[bytes, bytes]]) -> int:
    """Send one HTTP request through the middleware and return the status it sent back."""
    middleware = BearerAuthMiddleware(_ok_app, TOKEN)
    scope = {"type": "http", "headers": headers, "method": "POST", "path": "/"}
    status: list[int] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status.append(message["status"])

    await middleware(scope, receive, send)
    return status[0]


@pytest.mark.asyncio
async def test_request_with_correct_bearer_token_is_allowed() -> None:
    headers = [(b"authorization", f"Bearer {TOKEN}".encode())]
    assert await _run_request(headers) == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [
        [],  # no Authorization header
        [(b"authorization", b"Bearer wrong-token")],
        [(b"authorization", f"Basic {TOKEN}".encode())],  # wrong scheme
        [
            (b"authorization", f"Bearer {TOKEN}x".encode())
        ],  # token with extra characters
    ],
    ids=["missing", "wrong-token", "wrong-scheme", "token-with-suffix"],
)
async def test_request_without_valid_bearer_token_is_rejected(
    headers: list[tuple[bytes, bytes]],
) -> None:
    assert await _run_request(headers) == 401


@pytest.mark.asyncio
async def test_lifespan_scope_passes_through_without_a_token() -> None:
    """The MCP session manager's lifespan must not be blocked by the auth check."""
    called: list[str] = []

    async def inner(scope: MutableMapping[str, Any], receive: Any, send: Any) -> None:
        called.append(scope["type"])

    middleware = BearerAuthMiddleware(inner, TOKEN)

    async def receive() -> MutableMapping[str, Any]:
        return {}

    async def send(_: MutableMapping[str, Any]) -> None:
        return None

    await middleware({"type": "lifespan"}, receive, send)
    assert called == ["lifespan"]


def _tool_forever(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """A model that keeps calling a tool and never finishes. Stands in for a runaway loop."""
    return ModelResponse(parts=[ToolCallPart(tool_name="list_saved_places", args={})])


@pytest.mark.asyncio
async def test_runaway_tool_loop_is_stopped_by_the_tool_call_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cap is a property of the run, so the loop uses a local tool and no MCP server."""
    from pydantic_ai import Agent

    from commute.config import settings

    monkeypatch.setattr(settings, "agent_max_tool_calls", 3)
    agent: Agent[None, str] = Agent(FunctionModel(_tool_forever))

    @agent.tool_plain
    def list_saved_places() -> list[str]:
        return ["home"]

    with pytest.raises(UsageLimitExceeded):
        await run_capped(agent, "Loop forever.")
