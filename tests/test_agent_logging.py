"""Per-run logging from run_capped: the usage numbers the README promises are logged once per run.

Uses a FunctionModel that answers with text, so the run completes and the log line is written.
"""

import logging

import pytest
from pydantic_ai import Agent, ModelResponse, TextPart
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from commute.agent import run_capped


def _answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[TextPart("Dress warmly.")])


@pytest.mark.asyncio
async def test_run_logs_request_and_token_usage_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agent: Agent[None, str] = Agent(FunctionModel(_answer))
    caplog.set_level(logging.INFO, logger="commute.agent")

    result = await run_capped(agent, "What should I wear?")

    records = [r for r in caplog.records if r.name == "commute.agent"]
    assert len(records) == 1
    message = records[0].getMessage()
    assert "agent run finished" in message
    assert "requests=1" in message
    assert "tool_calls=0" in message
    assert f"input_tokens={result.usage.input_tokens}" in message
    assert f"output_tokens={result.usage.output_tokens}" in message
