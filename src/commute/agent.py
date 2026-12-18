from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic_ai import Agent
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models import Model

from commute.config import settings

DEFAULT_MCP_URL = "http://localhost:8000/mcp/"
HELSINKI = ZoneInfo("Europe/Helsinki")


def create_agent(
    model: str | Model = settings.model, mcp_url: str = DEFAULT_MCP_URL
) -> Agent:
    """Build the agent. Tests pass their own model, so no API key is needed to import this."""
    toolset = MCPToolset(
        mcp_url,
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


if __name__ == "__main__":
    agent = create_agent()
    result = agent.run_sync(
        "Tell me about the weather at home and work, and the next departures from home."
    )
    print(result.output)
