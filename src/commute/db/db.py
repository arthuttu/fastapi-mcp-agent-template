"""Provides database connection and session management for the application."""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import Pool
from sqlmodel.ext.asyncio.session import AsyncSession


def create_engine(
    url: str, *, echo: bool = False, poolclass: type[Pool] | None = None
) -> AsyncEngine:
    """Create an async engine for a PostgreSQL URL.

    The default pool keeps a few connections open for the app. Tests pass NullPool so
    no connection outlives the event loop that opened it.
    """
    if poolclass is not None:
        return create_async_engine(url, echo=echo, poolclass=poolclass)
    return create_async_engine(
        url,
        echo=echo,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,  # detect connections the server dropped
        pool_recycle=1800,  # seconds, so long-lived connections are replaced
        connect_args={"connect_timeout": 5},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a session factory for the given engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Dependency that provides a SQLAlchemy session for the duration of a request."""
    async with request.app.state.resources.session_factory() as session:
        yield session
