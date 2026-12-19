import pytest
from sqlmodel.ext.asyncio.session import AsyncSession

from commute.db.models import Location
from commute.db.repository import delete, get_by_alias, list_all, upsert


@pytest.mark.asyncio
async def test_get_location_by_alias_returns_none_when_location_does_not_exist(
    session: AsyncSession,
) -> None:
    assert await get_by_alias(session, "test_location") is None


@pytest.mark.asyncio
async def test_upsert_location_inserts_when_location_does_not_exist(
    session: AsyncSession,
) -> None:
    saved = await upsert(
        session,
        Location(
            alias="test_location", lat=60.2139, lon=24.8105, stop_id="HSL:2112402"
        ),
    )
    assert saved.id is not None
    assert saved.alias == "test_location"
    assert len(await list_all(session)) == 1


@pytest.mark.asyncio
async def test_upsert_location_updates_existing_location_when_alias_already_exists(
    session: AsyncSession,
) -> None:
    original = await upsert(
        session,
        Location(
            alias="test_location", lat=60.2139, lon=24.8105, stop_id="HSL:2112402"
        ),
    )
    updated = await upsert(
        session,
        Location(
            alias="test_location", lat=60.2130, lon=24.8200, stop_id="HSL:2112401"
        ),
    )
    assert updated.id == original.id
    assert updated.lat == 60.2130
    assert updated.lon == 24.8200
    assert updated.stop_id == "HSL:2112401"
    assert len(await list_all(session)) == 1


@pytest.mark.asyncio
async def test_list_all_returns_every_location(session: AsyncSession) -> None:
    await upsert(session, Location(alias="home", lat=60.2, lon=24.8, stop_id="HSL:1"))
    await upsert(session, Location(alias="work", lat=60.3, lon=24.9, stop_id="HSL:2"))
    aliases = sorted(location.alias for location in await list_all(session))
    assert aliases == ["home", "work"]


@pytest.mark.asyncio
async def test_delete_removes_location(session: AsyncSession) -> None:
    location = await upsert(
        session, Location(alias="home", lat=60.2, lon=24.8, stop_id="HSL:1")
    )
    await delete(session, location)
    assert await get_by_alias(session, "home") is None


@pytest.mark.asyncio
async def test_get_location_by_alias_returns_location_when_location_exists(
    session: AsyncSession,
) -> None:
    upsert_location = await upsert(
        session,
        Location(
            alias="test_location", lat=60.2139, lon=24.8105, stop_id="HSL:2112402"
        ),
    )
    location = await get_by_alias(session, "test_location")
    assert location is not None
    assert location.id == upsert_location.id
