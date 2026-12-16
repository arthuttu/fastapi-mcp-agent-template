"""FastAPI app factory: startup wiring, error mapping, and routes."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.status import HTTP_404_NOT_FOUND, HTTP_502_BAD_GATEWAY

from commute.api.routes import router
from commute.config import settings
from commute.errors import StopNotFound, UpstreamError
from commute.mcp_server import create_mcp_server
from commute.resources import open_resources
from commute.services import LocationNotFound


def create_app(database_url: str | None = None) -> FastAPI:
    """Build the app. Pass database_url to override the configured database (tests)."""
    url = database_url or settings.database_url

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None]:
        async with open_resources(url) as resources:
            fastapi_app.state.resources = resources
            # MCP reads the resources when its lifespan starts, so store them first.
            async with mcp.session_manager.run():
                yield

    fastapi_app = FastAPI(title="Commute Briefing", lifespan=lifespan)
    fastapi_app.include_router(router)

    # Build the MCP app before reading session_manager, which requires it.
    # streamable_http_path="/" makes the endpoint /mcp and avoids /mcp/mcp.
    mcp = create_mcp_server(lambda: fastapi_app.state.resources)
    fastapi_app.mount("/mcp", mcp.streamable_http_app(streamable_http_path="/"))

    @fastapi_app.exception_handler(LocationNotFound)
    async def location_not_found_handler(
        _: Request, exc: LocationNotFound
    ) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND, content={"detail": str(exc)}
        )

    @fastapi_app.exception_handler(StopNotFound)
    async def stop_not_found_handler(_: Request, exc: StopNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND, content={"detail": str(exc)}
        )

    # Covers UpstreamUnavailable, UpstreamAuthError and UpstreamBadResponse.
    # Their messages name the service but never include credentials.
    @fastapi_app.exception_handler(UpstreamError)
    async def upstream_error_handler(_: Request, exc: UpstreamError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_502_BAD_GATEWAY, content={"detail": str(exc)}
        )

    return fastapi_app


app = create_app()
