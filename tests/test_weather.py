from http import HTTPStatus
from typing import Any

import httpx
import pytest
import respx

from commute.clients.weather import URL, fetch_weather
from commute.domain.models import Weather
from commute.errors import UpstreamBadResponse


def _response_with(base: dict[str, Any], **current_overrides: Any) -> dict[str, Any]:
    """Return a copy of the base response with some 'current' values replaced."""
    return {**base, "current": {**base["current"], **current_overrides}}


@pytest.mark.asyncio
async def test_parses_current_weather(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=open_meteo_response)
    )
    weather = await fetch_weather(async_client, 60.2139, 24.8105)
    assert weather == Weather(
        temp_c=-5.7, precip_mm=0.03, wind_ms=4.0, description="slight snow"
    )


@pytest.mark.asyncio
async def test_sends_coordinates_and_units(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=open_meteo_response)
    )
    await fetch_weather(async_client, 60.2139, 24.8105)
    params = route.calls.last.request.url.params
    assert params["latitude"] == "60.2139"
    assert params["longitude"] == "24.8105"
    assert params["wind_speed_unit"] == "ms"
    assert params["timezone"] == "Europe/Helsinki"
    assert (
        params["current"] == "temperature_2m,precipitation,wind_speed_10m,weather_code"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code, description",
    [
        (0, "clear sky"),
        (61, "slight rain"),
        (999, "unknown (code 999)"),
    ],
)
async def test_weather_code_is_described(
    code: int,
    description: str,
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(
            HTTPStatus.OK, json=_response_with(open_meteo_response, weather_code=code)
        )
    )
    weather = await fetch_weather(async_client, 60.2139, 24.8105)
    assert weather.description == description


@pytest.mark.asyncio
async def test_missing_current_block_raises(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json={"latitude": 60.2})
    )
    with pytest.raises(UpstreamBadResponse):
        await fetch_weather(async_client, 60.2139, 24.8105)


@pytest.mark.asyncio
async def test_negative_precipitation_is_rejected(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(
            HTTPStatus.OK, json=_response_with(open_meteo_response, precipitation=-1.0)
        )
    )
    with pytest.raises(UpstreamBadResponse):
        await fetch_weather(async_client, 60.2139, 24.8105)


@pytest.mark.asyncio
async def test_bad_request_is_not_retried(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(
            HTTPStatus.BAD_REQUEST,
            json={"error": True, "reason": "Latitude must be in range of -90 to 90°."},
        )
    )
    with pytest.raises(UpstreamBadResponse):
        await fetch_weather(async_client, 999.0, 24.8105)
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_second_call_within_ttl_is_served_from_cache(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=open_meteo_response)
    )
    first = await fetch_weather(async_client, 60.2139, 24.8105)
    second = await fetch_weather(async_client, 60.2139, 24.8105)
    assert first == second
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_keyword_and_positional_calls_share_one_cache_entry(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    open_meteo_response: dict[str, Any],
) -> None:
    """The cache key must not depend on how the caller passed lat and lon."""
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=open_meteo_response)
    )
    await fetch_weather(async_client, 60.2139, 24.8105)
    await fetch_weather(async_client, lat=60.2139, lon=24.8105)
    assert route.call_count == 1
