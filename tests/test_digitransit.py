import copy
import json
from datetime import datetime
from http import HTTPStatus
from typing import Any

import httpx
import pytest
import respx

from commute.clients.digitransit import (
    URL,
    create_digitransit_client,
    fetch_departures,
)
from commute.config import settings
from commute.errors import StopNotFound, UpstreamAuthError, UpstreamBadResponse
from commute.timezones import HELSINKI

STOP_ID = "HSL:2112402"
HEADSIGN = "Itäkeskus (M) via Pitäjänmäki"


def _mock_body(respx_mock: respx.MockRouter, body: dict[str, Any]) -> respx.Route:
    return respx_mock.post(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=body)
    )


@pytest.mark.asyncio
async def test_parses_departures(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    digitransit_response: dict[str, Any],
) -> None:
    _mock_body(respx_mock, digitransit_response)
    departures = await fetch_departures(async_client, STOP_ID)

    assert len(departures) == 5
    delayed = departures[1]
    assert delayed.line == "15"
    assert delayed.headsign == HEADSIGN
    assert delayed.scheduled == datetime(2026, 12, 14, 12, 58, tzinfo=HELSINKI)
    assert delayed.realtime == datetime(2026, 12, 14, 12, 58, 13, tzinfo=HELSINKI)
    assert delayed.delay_s == 13
    assert delayed.realtime_confirmed is True


@pytest.mark.asyncio
async def test_early_departure_keeps_negative_delay(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    digitransit_response: dict[str, Any],
) -> None:
    # The sample has no early departure, so make one: 180 s before the 12:58 schedule.
    early_stoptime = digitransit_response["data"]["stop"]["stoptimesWithoutPatterns"][1]
    early_stoptime["realtimeDeparture"] = 46500
    early_stoptime["departureDelay"] = -180
    _mock_body(respx_mock, digitransit_response)

    early = (await fetch_departures(async_client, STOP_ID))[1]
    assert early.delay_s == -180
    assert early.realtime == datetime(2026, 12, 14, 12, 55, tzinfo=HELSINKI)
    assert early.realtime < early.scheduled


@pytest.mark.asyncio
async def test_timetable_only_departure_is_flagged(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    digitransit_response: dict[str, Any],
) -> None:
    _mock_body(respx_mock, digitransit_response)
    last = (await fetch_departures(async_client, STOP_ID))[4]
    assert last.realtime_confirmed is False
    assert last.realtime == last.scheduled


@pytest.mark.asyncio
async def test_sends_stop_and_count_in_query(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    digitransit_response: dict[str, Any],
) -> None:
    route = _mock_body(respx_mock, digitransit_response)
    await fetch_departures(async_client, STOP_ID, departures=3)
    sent = json.loads(route.calls.last.request.content)
    assert sent["variables"] == {"stopId": STOP_ID, "numberOfDepartures": 3}
    assert "departureDelay" in sent["query"]


@pytest.mark.asyncio
async def test_unknown_stop_raises_stop_not_found(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    _mock_body(respx_mock, {"data": {"stop": None}})
    with pytest.raises(StopNotFound) as exc:
        await fetch_departures(async_client, "HSL:0000000")
    assert exc.value.stop_id == "HSL:0000000"


@pytest.mark.asyncio
async def test_stop_without_departures_returns_empty_list(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    _mock_body(
        respx_mock,
        {
            "data": {
                "stop": {"name": "Leppävaaran asema", "stoptimesWithoutPatterns": []}
            }
        },
    )
    assert await fetch_departures(async_client, STOP_ID) == []


@pytest.mark.asyncio
async def test_graphql_errors_raise_bad_response(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    _mock_body(respx_mock, {"data": None, "errors": [{"message": "Validation error"}]})
    with pytest.raises(UpstreamBadResponse):
        await fetch_departures(async_client, STOP_ID)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [["not", "an", "object"], "plain text", None],
    ids=["list", "string", "null"],
)
async def test_non_object_response_raises_bad_response(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient, body: Any
) -> None:
    _mock_body(respx_mock, body)
    with pytest.raises(UpstreamBadResponse):
        await fetch_departures(async_client, STOP_ID)


@pytest.mark.asyncio
async def test_missing_data_object_raises_bad_response(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    _mock_body(respx_mock, {})
    with pytest.raises(UpstreamBadResponse):
        await fetch_departures(async_client, STOP_ID)


@pytest.mark.asyncio
async def test_missing_field_raises_bad_response(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
    digitransit_response: dict[str, Any],
) -> None:
    broken = copy.deepcopy(digitransit_response)
    del broken["data"]["stop"]["stoptimesWithoutPatterns"][0]["departureDelay"]
    _mock_body(respx_mock, broken)
    with pytest.raises(UpstreamBadResponse):
        await fetch_departures(async_client, STOP_ID)


@pytest.mark.asyncio
async def test_rejected_key_is_not_retried(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    route = respx_mock.post(URL).mock(
        return_value=httpx.Response(HTTPStatus.UNAUTHORIZED)
    )
    with pytest.raises(UpstreamAuthError):
        await fetch_departures(async_client, STOP_ID)
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_client_sends_subscription_key() -> None:
    async with create_digitransit_client() as client:
        assert (
            client.headers["digitransit-subscription-key"]
            == settings.digitransit_api_key
        )
