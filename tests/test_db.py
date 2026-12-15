
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel import select

from commute.db.db import (
    create_session_factory,
)
from commute.db.models import Location


@pytest.mark.asyncio
async def test_location_round_trip(engine: AsyncEngine) -> None:
    factory = create_session_factory(engine)
    async with factory() as session:
        session.add(
            Location(alias="home", lat=60.2139, lon=24.8105, stop_id="HSL:2112402")
        )
        await session.commit()

    async with factory() as session:
        found = (
            await session.exec(select(Location).where(Location.alias == "home"))
        ).one()
        assert found.id is not None
        assert found.stop_id == "HSL:2112402"
        assert found.lat == 60.2139


@pytest.mark.asyncio
async def test_duplicate_alias_is_rejected(engine: AsyncEngine) -> None:
    factory = create_session_factory(engine)
    async with factory() as session:
        session.add(Location(alias="home", lat=60.2, lon=24.8, stop_id="HSL:1"))
        await session.commit()

    async with factory() as session:
        session.add(Location(alias="home", lat=60.3, lon=24.9, stop_id="HSL:2"))
        with pytest.raises(IntegrityError):
            await session.commit()


@pytest.mark.asyncio
async def test_tables_survive_new_sessions(engine: AsyncEngine) -> None:
    # StaticPool reuses one connection; without it, a new session would see no tables.
    async with create_session_factory(engine)() as session:
        assert (await session.exec(select(Location))).all() == []
