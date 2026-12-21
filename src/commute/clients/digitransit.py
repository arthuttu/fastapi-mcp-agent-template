"""Digitransit (HSL) GraphQL client for stop departures."""

import asyncio
from datetime import datetime
from typing import Final

import httpx

from commute.clients.upstream import request_json
from commute.config import settings
from commute.domain.models import Departure
from commute.errors import StopNotFound, UpstreamBadResponse
from commute.timezones import HELSINKI

URL: Final[str] = "https://api.digitransit.fi/routing/v2/finland/gtfs/v1"
SERVICE: Final[str] = "Digitransit"

QUERY: Final[str] = """
query GetStopDepartures($stopId: String!, $numberOfDepartures: Int!) {
  stop(id: $stopId) {
    name
    stoptimesWithoutPatterns(numberOfDepartures: $numberOfDepartures) {
      scheduledDeparture
      realtimeDeparture
      departureDelay
      realtime
      serviceDay
      headsign
      trip {
        route {
          shortName
          mode
        }
      }
    }
  }
}
"""


async def fetch_departures(
    client: httpx.AsyncClient, stop_gtfs_id: str, departures: int = 5
) -> list[Departure]:
    variables = {"stopId": stop_gtfs_id, "numberOfDepartures": departures}
    data = await _post_graphql(client, variables)
    return _parse_departures(data, stop_gtfs_id)


async def _post_graphql(
    client: httpx.AsyncClient, variables: dict[str, str | int]
) -> dict:
    body = await request_json(
        client, "POST", URL, SERVICE, json={"query": QUERY, "variables": variables}
    )
    if not isinstance(body, dict):
        raise UpstreamBadResponse("Digitransit response is not a JSON object")
    if body.get("errors"):
        raise UpstreamBadResponse(f"Digitransit GraphQL errors: {body['errors']}")
    data = body.get("data")
    if not isinstance(data, dict):
        raise UpstreamBadResponse("Digitransit response has no 'data' object")
    return data


def _parse_departures(data: dict, stop_id: str) -> list[Departure]:
    stop = data.get("stop")
    if stop is None:
        raise StopNotFound(stop_id)

    try:
        result: list[Departure] = []
        for st in stop["stoptimesWithoutPatterns"]:
            day = st["serviceDay"]
            route = st["trip"]["route"]
            result.append(
                Departure(
                    line=route["shortName"] or "?",
                    headsign=st["headsign"],
                    scheduled=_to_datetime(day, st["scheduledDeparture"]),
                    realtime=_to_datetime(day, st["realtimeDeparture"]),
                    delay_s=st["departureDelay"],
                    realtime_confirmed=st["realtime"],  # API bool, not the datetime
                )
            )
    except (KeyError, TypeError, ValueError) as exc:  # ValidationError is a ValueError
        raise UpstreamBadResponse("Unexpected Digitransit response shape") from exc
    return result


def _to_datetime(service_day_in_seconds: int, realtime_in_seconds: int) -> datetime:
    time_in_seconds = service_day_in_seconds + realtime_in_seconds
    return datetime.fromtimestamp(time_in_seconds, tz=HELSINKI)


def create_digitransit_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"digitransit-subscription-key": settings.digitransit_api_key},
        timeout=httpx.Timeout(5.0, connect=2.0),
    )


async def main() -> None:  # pragma: no cover - manual CLI helper, run via __main__
    import argparse

    parser = argparse.ArgumentParser(
        description="Print upcoming departures for an HSL stop."
    )
    parser.add_argument(
        "--stop-id",
        default="HSL:2112402",
        help="GTFS stop ID, e.g. HSL:2112402 (default)",
    )
    parser.add_argument(
        "--departures",
        type=int,
        choices=range(1, 11),
        default=5,
        help="Number of departures to fetch (default=5)",
    )
    args = parser.parse_args()

    async with create_digitransit_client() as client:
        departures = await fetch_departures(client, args.stop_id, args.departures)
        for d in departures:
            print(d)


if __name__ == "__main__":
    asyncio.run(main())
