"""Shared resources for the whole app. One owner creates them and closes them."""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from commute.clients.digitransit import create_digitransit_client
from commute.clients.weather import create_weather_client
from commute.db.db import create_engine, create_session_factory


@dataclass(frozen=True)
class AppResources:
    """Resources shared by the REST routes and the MCP tools."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    # Digitransit requires the subscription key header, so it gets its own client.
    digitransit_client: httpx.AsyncClient
    # Open-Meteo is keyless. Keeping its client separate stops the key leaking to it.
    weather_client: httpx.AsyncClient


@asynccontextmanager
async def open_resources(database_url: str) -> AsyncGenerator[AppResources]:
    """Create every shared resource, and close them in reverse order on exit."""
    async with AsyncExitStack() as stack:
        engine = create_engine(database_url)
        # Registered first, so it runs last: the client closes before the engine.
        stack.push_async_callback(engine.dispose)
        # The schema is managed by Alembic. Run `make db-migrate` before starting the app.
        digitransit_client = await stack.enter_async_context(
            create_digitransit_client()
        )
        weather_client = await stack.enter_async_context(create_weather_client())
        yield AppResources(
            engine=engine,
            session_factory=create_session_factory(engine),
            digitransit_client=digitransit_client,
            weather_client=weather_client,
        )
