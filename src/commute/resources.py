"""Shared resources for the whole app. One owner creates them and closes them."""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from commute.db.db import create_db_and_tables, create_engine, create_session_factory


@dataclass(frozen=True)
class AppResources:
    """Resources shared by the REST routes and the MCP tools."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    http_client: httpx.AsyncClient


@asynccontextmanager
async def open_resources(database_url: str) -> AsyncGenerator[AppResources]:
    """Create every shared resource, and close them in reverse order on exit."""
    async with AsyncExitStack() as stack:
        engine = create_engine(database_url)
        # Registered first, so it runs last: the client closes before the engine.
        stack.push_async_callback(engine.dispose)
        await create_db_and_tables(engine)
        client = await stack.enter_async_context(
            httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0))
        )
        yield AppResources(
            engine=engine,
            session_factory=create_session_factory(engine),
            http_client=client,
        )
