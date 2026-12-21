"""FastAPI app factory: startup wiring, error mapping, and routes."""

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from commute.api.routes import router
from commute.auth import BearerAuthMiddleware
from commute.config import settings
from commute.errors import StopNotFound, UpstreamError
from commute.logging_setup import REQUEST_ID_HEADER, configure_logging, request_id_var
from commute.mcp_server import create_mcp_server
from commute.resources import open_resources
from commute.services import LocationNotFound

configure_logging()
logger = logging.getLogger(__name__)


def create_app(database_url: str | None = None) -> FastAPI:
    """Build the app. Pass database_url to override the configured database (tests)."""
    url = database_url or settings.database_url
    if settings.auth_required and not settings.auth_token:
        raise RuntimeError(
            "AUTH_REQUIRED is true but AUTH_TOKEN is not set. Set AUTH_TOKEN before starting the API."
        )
    if not settings.auth_token:
        logger.warning(
            "AUTH_TOKEN is not set: the REST API and /mcp accept unauthenticated requests."
        )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None]:
        async with open_resources(url) as resources:
            fastapi_app.state.resources = resources
            # MCP reads the resources when its lifespan starts, so store them first.
            async with mcp.session_manager.run():
                yield

    fastapi_app = FastAPI(title="Commute Briefing", lifespan=lifespan)
    # Read per request by the REST dependency. None means open (local development).
    fastapi_app.state.auth_token = settings.auth_token

    @fastapi_app.middleware("http")
    async def log_requests(request: Request, call_next):
        # Reuse the caller's request ID when it sends one, so a trace spans both systems.
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        try:
            start_time = time.perf_counter()
            response = await call_next(request)
            response_time = time.perf_counter() - start_time
            logger.info(
                "request finished",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_s": round(response_time, 4),
                },
            )
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            request_id_var.reset(token)

    fastapi_app.include_router(router)

    @fastapi_app.get("/health", tags=["Health"])
    async def health() -> dict[str, str]:
        """Liveness only: reports the process is up. It does not check the database or upstreams,
        so an upstream outage does not make the container look dead and get restarted."""
        return {"status": "ok"}

    # Build the MCP app before reading session_manager, which requires it.
    # streamable_http_path="/" makes the endpoint /mcp and avoids /mcp/mcp.
    mcp = create_mcp_server(lambda: fastapi_app.state.resources)
    mcp_app = mcp.streamable_http_app(streamable_http_path="/")
    if settings.auth_token:
        mcp_app = BearerAuthMiddleware(mcp_app, settings.auth_token)
    fastapi_app.mount("/mcp", mcp_app)

    @fastapi_app.exception_handler(LocationNotFound)
    async def location_not_found_handler(
        _: Request, exc: LocationNotFound
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)}
        )

    @fastapi_app.exception_handler(StopNotFound)
    async def stop_not_found_handler(_: Request, exc: StopNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)}
        )

    # Covers UpstreamUnavailable, UpstreamAuthError and UpstreamBadResponse.
    # Their messages name the service but never include credentials.
    @fastapi_app.exception_handler(UpstreamError)
    async def upstream_error_handler(_: Request, exc: UpstreamError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY, content={"detail": str(exc)}
        )

    return fastapi_app


app = create_app()
