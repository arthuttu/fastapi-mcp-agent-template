import asyncio
import logging
import time
from datetime import datetime

from pydantic_ai import Agent, AgentRunResult
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from commute.config import settings
from commute.timezones import HELSINKI

DEFAULT_MCP_URL = "http://localhost:8000/mcp/"

logger = logging.getLogger(__name__)


def usage_limits() -> UsageLimits:
    """Hard caps for one run, so a model stuck in a tool-calling loop stops early."""
    return UsageLimits(
        tool_calls_limit=settings.agent_max_tool_calls,
        request_limit=settings.agent_max_requests,
    )


async def run_capped[DepsT](
    agent: Agent[DepsT, str], prompt: str
) -> AgentRunResult[str]:
    """Run the agent with usage caps, and log token use, tool calls and latency once per run.

    Raises pydantic_ai.exceptions.UsageLimitExceeded when a cap is reached, so the caller
    can report the failure rather than retrying into the same loop.
    """
    start = time.perf_counter()
    result = await agent.run(prompt, usage_limits=usage_limits())
    usage = result.usage
    logger.info(
        "agent run finished in %.2fs: requests=%d tool_calls=%d input_tokens=%d output_tokens=%d",
        time.perf_counter() - start,
        usage.requests,
        usage.tool_calls,
        usage.input_tokens,
        usage.output_tokens,
    )
    return result


def create_agent(
    model: str | Model = settings.model, mcp_url: str = DEFAULT_MCP_URL
) -> Agent[None, str]:
    """Build the agent. Tests pass their own model, so no API key is needed to import this."""
    # Send the bearer token only when one is configured. Local dev runs without auth.
    headers = (
        {"Authorization": f"Bearer {settings.auth_token}"}
        if settings.auth_token
        else None
    )
    toolset = MCPToolset(
        mcp_url,
        headers=headers,
        tool_error_behavior="failed",  # if the tool fails, continue run without retries. (clients are doing the retries)
    )
    agent = Agent(
        model,
        toolsets=[toolset],
        description="Agent to query departures and weather",
        instructions=(
            "Return a short sentence of the next departure and use the weather information to guide how to dress.\n"
            "Rules:\n"
            "- If a tool reports an error, say so and don't guess\n"
            "- Never guess departures\n"
            "Weather examples:\n"
            "- When it rains: take an umbrella.\n"
            "- If it is slippery: walk carefully\n"
        ),
    )

    @agent.instructions
    def current_time() -> str:
        now = datetime.now(HELSINKI)
        return (
            f"The current time is {now:%H:%M} ({now:%A %d %B %Y}) in Europe/Helsinki. "
            "Treat departures before this time as already gone."
        )

    return agent


async def _main() -> None:  # pragma: no cover - manual CLI helper, run via __main__
    agent = create_agent()
    async with agent:
        result = await run_capped(
            agent,
            "Tell me about the weather at home and work, and the next departures from home.",
        )
    print(result.output)


if __name__ == "__main__":
    asyncio.run(_main())
