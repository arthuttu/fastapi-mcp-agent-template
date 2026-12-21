"""Open-Meteo client for current weather. No API key required."""

import asyncio
from typing import Final

import httpx

from commute.clients.upstream import request_json
from commute.domain.models import Weather
from commute.errors import UpstreamBadResponse
from commute.weather_cache import weather_cache

URL: Final[str] = "https://api.open-meteo.com/v1/forecast"
SERVICE: Final[str] = "Open-Meteo"

# WMO weather interpretation codes, as documented by Open-Meteo.
# See: https://open-meteo.com/en/docs#weather_variable_documentation
WMO_DESCRIPTIONS: Final[dict[int, str]] = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing rime fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    56: "light freezing drizzle",
    57: "dense freezing drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "slight snow",
    73: "moderate snow",
    75: "heavy snow",
    77: "snow grains",
    80: "slight rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    85: "slight snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with slight hail",
    99: "thunderstorm with heavy hail",
}


@weather_cache
async def fetch_weather(client: httpx.AsyncClient, lat: float, lon: float) -> Weather:
    """Fetch the current weather for a given latitude and longitude."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,precipitation,wind_speed_10m,weather_code",
        "wind_speed_unit": "ms",
        "timezone": "Europe/Helsinki",
    }
    body = await request_json(client, "GET", URL, SERVICE, params=params)
    return _parse_weather(body)


def _parse_weather(body: dict) -> Weather:
    try:
        current = body["current"]
        code = int(current["weather_code"])
        return Weather(
            temp_c=current["temperature_2m"],
            precip_mm=current["precipitation"],
            wind_ms=current["wind_speed_10m"],
            description=WMO_DESCRIPTIONS.get(code, f"unknown (code {code})"),
        )
    except (KeyError, TypeError, ValueError) as exc:  # ValidationError is a ValueError
        raise UpstreamBadResponse("Unexpected Open-Meteo response shape") from exc


def create_weather_client() -> httpx.AsyncClient:
    """Create the keyless HTTP client for Open-Meteo. Keep it separate from Digitransit."""
    return httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0))


async def main() -> None:  # pragma: no cover - manual CLI helper, run via __main__
    import argparse

    parser = argparse.ArgumentParser(
        description="Print the current weather for a location."
    )
    parser.add_argument(
        "--latitude", type=float, default=60.2139, help="latitude (default=60.2139)"
    )
    parser.add_argument(
        "--longitude", type=float, default=24.8105, help="longitude (default=24.8105)"
    )
    args = parser.parse_args()

    async with create_weather_client() as client:
        weather = await fetch_weather(client, args.latitude, args.longitude)
        print(weather)


if __name__ == "__main__":
    asyncio.run(main())
