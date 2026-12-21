"""MCP server exposing the commute tools. Tools call services, never the HTTP routes."""

import functools
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from commute import services
from commute.api.schemas import LocationResponse
from commute.domain.models import Departure, Weather
from commute.errors import StopNotFound, UpstreamError
from commute.resources import AppResources
from commute.services import LocationNotFound

logger = logging.getLogger(__name__)

# The same length limit as the REST API's alias field, so both interfaces accept the same aliases.
PlaceAlias = Annotated[str, Field(min_length=1, max_length=50)]


def timeit[**P, R](func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Log the duration of each tool call, including the place alias when there is one."""

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        alias = kwargs.get("place_alias", "-")
        # Log the start too, so the order of concurrent or repeated calls is visible.
        logger.info("%s for %s started", wrapper.__name__, alias)
        start = time.perf_counter()
        try:
            return await func(*args, **kwargs)
        finally:
            logger.info(
                "%s for %s took %.2f seconds",
                wrapper.__name__,
                alias,
                time.perf_counter() - start,
            )

    return wrapper


def create_mcp_server(get_resources: Callable[[], AppResources]) -> MCPServer:
    """Build the MCP server with its tools.

    get_resources is called when the MCP lifespan starts, which happens during FastAPI
    startup. The caller must make the resources available before then.
    """

    @asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncGenerator[AppResources]:
        yield get_resources()

    server = MCPServer(
        "commute",
        description="Saved commute places, live HSL departures and current weather.",
        lifespan=lifespan,
    )

    @server.tool()
    @timeit
    async def list_saved_places(
        ctx: Context[AppResources, Any],
    ) -> list[LocationResponse]:
        """List the saved places. Each alias can be used with the other tools."""
        resources = ctx.request_context.lifespan_context
        async with resources.session_factory() as session:
            locations = await services.list_locations(session)
        return [LocationResponse.model_validate(loc) for loc in locations]

    @server.tool()
    @timeit
    async def get_live_departures(
        place_alias: PlaceAlias,
        ctx: Context[AppResources, Any],
        count: Annotated[int, Field(ge=1, le=10)] = 5,
    ) -> list[Departure]:
        """Next departures from a saved place's stop, soonest first.

        place_alias must be a saved alias from list_saved_places. Times are
        timezone-aware Helsinki time. delay_s is in seconds, negative means early.
        An unknown alias returns an error that lists the valid aliases.
        """
        resources = ctx.request_context.lifespan_context
        try:
            async with resources.session_factory() as session:
                return await services.get_departures(
                    session, resources.digitransit_client, place_alias, count
                )
        except (LocationNotFound, StopNotFound, UpstreamError) as exc:
            # ToolError keeps the message, which lists the valid aliases, visible to the LLM.
            raise ToolError(str(exc)) from exc

    @server.tool()
    @timeit
    async def get_commute_weather(
        place_alias: PlaceAlias, ctx: Context[AppResources, Any]
    ) -> Weather:
        """Current weather at a saved place.

        place_alias must be a saved alias from list_saved_places. temp_c is in
        degrees Celsius, precip_mm in millimeters, wind_ms in metres per second.
        An unknown alias returns an error that lists the valid aliases.
        """
        resources = ctx.request_context.lifespan_context
        try:
            async with resources.session_factory() as session:
                return await services.get_weather(
                    session, resources.weather_client, place_alias
                )
        except (LocationNotFound, UpstreamError) as exc:
            # ToolError keeps the message, which lists the valid aliases, visible to the LLM.
            raise ToolError(str(exc)) from exc

    return server
