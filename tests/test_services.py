from datetime import datetime
from typing import Literal
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio

from commute import services
from commute.domain.models import Departure, Weather
from commute.errors import UpstreamUnavailable
from commute.services import LocationNotFound
from commute.timezones import HELSINKI


@pytest_asyncio.fixture(name="home")
async def home_impl(session) -> Literal["home"]:
    """Create a saved location with alias 'home' for testing."""
    await services.save_location(session, "home", 60.2, 24.8, "HSL:1")
    return "home"


@pytest_asyncio.fixture(name="work")
async def work_impl(session) -> Literal["work"]:
    """Create a saved location with alias 'work' for testing."""
    await services.save_location(session, "work", 60.3, 24.8, "HSL:2")
    return "work"


@pytest.mark.asyncio
async def test_list_locations_returns_all_saved_locations(home, work, session):
    locations = await services.list_locations(session)
    assert len(locations) == 2
    aliases = {loc.alias for loc in locations}
    assert aliases == {home, work}


@pytest.mark.asyncio
async def test_save_location_creates_and_updates(session):
    # Create a new location
    loc = await services.save_location(session, "gym", 60.4, 24.9, "HSL:3")
    assert loc.alias == "gym"
    assert loc.lat == 60.4
    assert loc.lon == 24.9
    assert loc.stop_id == "HSL:3"

    # Update the existing location
    updated_loc = await services.save_location(session, "gym", 60.5, 25.0, "HSL:4")
    assert updated_loc.id == loc.id, (
        f"Expected same ID for updated location, got {updated_loc.id} and {loc.id}"
    )
    assert updated_loc.lat == 60.5
    assert updated_loc.lon == 25.0
    assert updated_loc.stop_id == "HSL:4"


@pytest.mark.asyncio
async def test_delete_location_removes_saved_location(session, home) -> None:
    await services.delete_location(session, home)
    locations = await services.list_locations(session)
    assert all(loc.alias != home for loc in locations)


@pytest.mark.asyncio
async def test_delete_unknown_location_raises_location_not_found(session) -> None:
    with pytest.raises(LocationNotFound):
        await services.delete_location(session, "unknown")


@pytest.mark.asyncio
async def test_get_departures_uses_saved_stop_id(session, home, monkeypatch) -> None:
    expected = [
        Departure(
            line="15",
            headsign="Itäkeskus (M) via Pitäjänmäki",
            scheduled=datetime(2026, 12, 14, 12, 58, tzinfo=HELSINKI),
            realtime=datetime(2026, 12, 14, 12, 58, 13, tzinfo=HELSINKI),
            delay_s=13,
            realtime_confirmed=True,
        )
    ]
    fake = AsyncMock(return_value=expected)
    monkeypatch.setattr(services, "fetch_departures", fake)

    async with httpx.AsyncClient() as client:
        result = await services.get_departures(session, client, home, count=3)

    assert result == expected
    fake.assert_awaited_once_with(client, "HSL:1", 3)


@pytest.mark.asyncio
async def test_unknown_alias_lists_known_aliases(session, home) -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(LocationNotFound) as exc_info:
            await services.get_weather(session, client, "work")
    assert home in str(exc_info.value)


@pytest.mark.asyncio
async def test_briefing_propagates_upstream_error(session, home, monkeypatch) -> None:
    monkeypatch.setattr(
        services, "fetch_departures", AsyncMock(side_effect=UpstreamUnavailable("down"))
    )
    weather = Weather(temp_c=-3.0, precip_mm=0.0, wind_ms=2.0, description="clear sky")
    monkeypatch.setattr(services, "fetch_weather", AsyncMock(return_value=weather))
    async with httpx.AsyncClient() as client:
        with pytest.raises(UpstreamUnavailable):
            await services.get_briefing(session, client, client, home)
