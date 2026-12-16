import asyncio
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from commute.clients.digitransit import fetch_departures
from commute.clients.weather import fetch_weather
from commute.db.models import Location
from commute.db.repository import delete, get_by_alias, list_all, upsert
from commute.domain.models import Briefing, Departure, Weather


class LocationNotFound(Exception):
    """No saved location has this alias."""

    def __init__(self, alias: str, known: list[str]) -> None:
        super().__init__(
            f"Location {alias!r} not found. Known aliases: {', '.join(known) or 'none'}"
        )
        self.alias = alias
        self.known = known


async def list_locations(session: AsyncSession) -> list[Location]:
    """List all saved locations."""
    return await list_all(session)


async def _require_location(session: AsyncSession, alias: str) -> Location:
    location = await get_by_alias(session, alias)
    if location is None:
        raise LocationNotFound(alias, [loc.alias for loc in await list_all(session)])
    return location


async def save_location(
    session: AsyncSession, alias: str, lat: float, lon: float, stop_id: str
) -> Location:
    """Save a location, creating or updating it."""
    return await upsert(
        session, Location(alias=alias, lat=lat, lon=lon, stop_id=stop_id)
    )


async def delete_location(session: AsyncSession, alias: str) -> None:
    """Delete a saved location by its alias."""
    location = await _require_location(session, alias)
    return await delete(session, location)


async def get_departures(
    session: AsyncSession, digitransit_client: AsyncClient, alias: str, count: int = 5
) -> list[Departure]:
    """Get the next departures from a saved location's stop."""
    location = await _require_location(session, alias)
    return await fetch_departures(digitransit_client, location.stop_id, count)


async def get_weather(
    session: AsyncSession, weather_client: AsyncClient, alias: str
) -> Weather:
    """Get the current weather at a saved location."""
    location = await _require_location(session, alias)
    return await fetch_weather(weather_client, location.lat, location.lon)


async def get_briefing(
    session: AsyncSession,
    digitransit_client: AsyncClient,
    weather_client: AsyncClient,
    alias: str,
) -> Briefing:
    """Get a briefing for a saved location, including departures and weather."""
    location = await _require_location(session, alias)

    # Run the two upstream requests concurrently, since they are independent.
    # if one fails, the other is not cancelled but both tasks are short lived httpx calls with timeouts,
    # so we don't need to worry about resource leaks.
    departures, weather = await asyncio.gather(
        fetch_departures(digitransit_client, location.stop_id),
        fetch_weather(weather_client, location.lat, location.lon),
    )
    return Briefing(
        alias=alias,
        departures=departures,
        weather=weather,
        generated_at=datetime.now(tz=UTC),
    )
