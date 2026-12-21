import pytest
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel import select

from commute.db.models import Location
from commute.db.repository import list_all


@pytest.mark.asyncio
async def test_location_round_trip(session) -> None:
    session.add(Location(alias="home", lat=60.2139, lon=24.8105, stop_id="HSL:2112402"))
    await session.commit()

    found = (await session.exec(select(Location).where(Location.alias == "home"))).one()
    assert found.id is not None
    assert found.stop_id == "HSL:2112402"
    assert found.lat == 60.2139


@pytest.mark.asyncio
async def test_duplicate_alias_is_rejected_by_the_database(session) -> None:
    """The unique index is enforced by PostgreSQL, not just by application code."""
    session.add(Location(alias="home", lat=60.2, lon=24.8, stop_id="HSL:1"))
    await session.commit()

    session.add(Location(alias="home", lat=60.3, lon=24.9, stop_id="HSL:2"))
    with pytest.raises(IntegrityError):
        await session.commit()


@pytest.mark.asyncio
async def test_alias_longer_than_the_column_is_rejected(session) -> None:
    """VARCHAR(50) is enforced by PostgreSQL. SQLite would have accepted this."""
    session.add(Location(alias="a" * 51, lat=60.2, lon=24.8, stop_id="HSL:1"))
    with pytest.raises(DataError):
        await session.commit()


@pytest.mark.asyncio
async def test_session_starts_with_an_empty_table(session) -> None:
    """Every test starts clean, because the session fixture rolls back what it wrote."""
    assert await list_all(session) == []
    session.add(Location(alias="leftover", lat=60.2, lon=24.8, stop_id="HSL:1"))
    await session.commit()
    assert len(await list_all(session)) == 1


@pytest.mark.asyncio
async def test_committed_row_is_hidden_from_other_connections(
    engine: AsyncEngine, session
) -> None:
    """The rollback wraps the whole test, so a commit inside it is invisible outside."""
    session.add(Location(alias="work", lat=60.3, lon=24.9, stop_id="HSL:2"))
    await session.commit()

    async with engine.connect() as connection:
        rows = (await connection.execute(select(Location.alias))).all()
    assert rows == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lat, lon",
    [(90.5, 24.8), (-90.5, 24.8), (60.2, 180.5)],
    ids=["lat-above-90", "lat-below-minus-90", "lon-above-180"],
)
async def test_out_of_range_coordinates_are_rejected_by_the_database(
    session, lat: float, lon: float
) -> None:
    """Range checks live in PostgreSQL too, so a writer that skips the API cannot store bad data."""
    session.add(Location(alias="home", lat=lat, lon=lon, stop_id="HSL:1"))
    with pytest.raises(IntegrityError):
        await session.commit()
