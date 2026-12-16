from typing import Annotated

from fastapi import APIRouter, Depends, Query
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession
from starlette.status import HTTP_201_CREATED

from commute.api.deps import get_digitransit_client, get_weather_client
from commute.api.schemas import LocationRequest, LocationResponse
from commute.db.db import get_session
from commute.domain.models import Briefing, Departure, Weather
from commute.services import (
    get_briefing,
    get_departures,
    get_weather,
    list_locations,
    save_location,
)

router = APIRouter(prefix="/api/v1", tags=["Commute Briefing"])

# Annotated aliases keep the Depends() out of defaults (avoids ruff B008).
AsyncSessionDep = Annotated[AsyncSession, Depends(get_session)]
DigitransitClientDep = Annotated[AsyncClient, Depends(get_digitransit_client)]
WeatherClientDep = Annotated[AsyncClient, Depends(get_weather_client)]


@router.post(
    "/locations", status_code=HTTP_201_CREATED, response_model=LocationResponse
)
async def create_location(
    body: LocationRequest, session: AsyncSessionDep
) -> LocationResponse:
    """Save a location, or update it if the alias already exists."""
    location = await save_location(
        session, body.alias, body.lat, body.lon, body.stop_id
    )
    return LocationResponse.model_validate(location)


@router.get("/locations", response_model=list[LocationResponse])
async def read_locations(session: AsyncSessionDep) -> list[LocationResponse]:
    """List all saved locations."""
    return [
        LocationResponse.model_validate(loc) for loc in await list_locations(session)
    ]


@router.get("/departures/{alias}", response_model=list[Departure])
async def departures(
    alias: str,
    session: AsyncSessionDep,
    digitransit: DigitransitClientDep,
    count: Annotated[int, Query(ge=1, le=10)] = 5,
) -> list[Departure]:
    """Get the next departures from a saved location's stop."""
    return await get_departures(session, digitransit, alias, count)


@router.get("/weather/{alias}", response_model=Weather)
async def weather(
    alias: str, session: AsyncSessionDep, weather_client: WeatherClientDep
) -> Weather:
    """Get the current weather at a saved location."""
    return await get_weather(session, weather_client, alias)


@router.get("/briefing/{alias}", response_model=Briefing)
async def briefing(
    alias: str,
    session: AsyncSessionDep,
    digitransit: DigitransitClientDep,
    weather_client: WeatherClientDep,
) -> Briefing:
    """Get departures and weather for a saved location."""
    return await get_briefing(session, digitransit, weather_client, alias)
