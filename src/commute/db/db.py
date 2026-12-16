"""Provides database connection and session management for the application."""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession


def create_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    """Create an async SQLAlchemy engine for the given URL. memory for testing, else a file."""
    if ":memory:" in url:
        # One shared connection, otherwise each connection gets its own empty DB.
        return create_async_engine(
            url,
            echo=echo,
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
    return create_async_engine(url, echo=echo)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a session factory for the given engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def create_db_and_tables(engine: AsyncEngine) -> None:
    """Create the database and tables if they do not exist. TODO: switch to alembic for migrations."""
    # Import models here to ensure they are registered with SQLModel before creating tables
    from commute.db import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Dependency that provides a SQLAlchemy session for the duration of a request."""
    async with request.app.state.resources.session_factory() as session:
        yield session
