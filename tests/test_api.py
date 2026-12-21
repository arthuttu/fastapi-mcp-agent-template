"""HTTP API tests. The real lifespan runs against the test PostgreSQL database."""

import asyncio
from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Final
from unittest.mock import ANY, AsyncMock

import httpx
import pytest
import pytest_asyncio
import respx

from commute import services
from commute.clients.digitransit import URL as DIGITRANSIT_URL
from commute.clients.weather import URL as OPEN_METEO_URL
from commute.config import settings
from commute.domain.models import Weather
from commute.errors import StopNotFound, UpstreamUnavailable
from commute.main import create_app

HOME: Final[dict[str, str | float]] = {
    "alias": "home",
    "lat": 60.2,
    "lon": 24.8,
    "stop_id": "HSL:1",
}
WEATHER: Final[Weather] = Weather(
    temp_c=-5.7, precip_mm=0.0, wind_ms=4.0, description="slight snow"
)
LOCATIONS_URL: Final[str] = "/api/v1/locations"
WEATHER_URL: Final[str] = "/api/v1/weather/"
DEPARTURES_URL: Final[str] = "/api/v1/departures/"
BRIEFING_URL: Final[str] = "/api/v1/briefing/"


TEST_AUTH_TOKEN: Final[str] = "test-api-token"


@pytest.fixture(autouse=True)
def auth_token_for_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """create_app reads settings.auth_token, so every test app gets the test token."""
    monkeypatch.setattr(settings, "auth_token", TEST_AUTH_TOKEN)


@pytest_asyncio.fixture(name="client")
async def client_impl(
    migrated_database_url: str, clean_db: None
) -> AsyncIterator[httpx.AsyncClient]:
    """Client for an app whose lifespan has started, so app.state is populated.

    The lifespan runs in its own task. The MCP session manager opens an anyio task
    group, which must be exited in the task that entered it. pytest-asyncio runs
    fixture setup and teardown in different tasks, so we keep the lifespan in one.
    The app commits for real, so clean_db empties the tables after each test.
    """
    app = create_app(migrated_database_url)
    started = asyncio.Event()
    stop = asyncio.Event()

    async def run_lifespan() -> None:
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    lifespan_task = asyncio.create_task(run_lifespan())
    await started.wait()
    try:
        transport = httpx.ASGITransport(app=app)
        # Requests carry the test token, so the REST routes accept them. Auth-specific tests
        # build their own clients without it.
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={"Authorization": f"Bearer {TEST_AUTH_TOKEN}"},
        ) as client:
            yield client
    finally:
        stop.set()
        await lifespan_task


@pytest.mark.asyncio
async def test_health_reports_ok_without_checking_dependencies(
    client: httpx.AsyncClient,
) -> None:
    """The container healthcheck depends on this. It must not touch the database or upstreams."""
    resp = await client.get("/health")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_create_then_list_locations(client: httpx.AsyncClient) -> None:
    created = await client.post(LOCATIONS_URL, json=HOME)
    assert created.status_code == HTTPStatus.CREATED
    assert created.json()["alias"] == "home"

    listed = await client.get(LOCATIONS_URL)
    assert [loc["alias"] for loc in listed.json()] == ["home"]


@pytest.mark.asyncio
async def test_delete_removes_saved_location(client: httpx.AsyncClient) -> None:
    await client.post(LOCATIONS_URL, json=HOME)

    resp = await client.delete(f"{LOCATIONS_URL}/home")

    assert resp.status_code == HTTPStatus.NO_CONTENT
    listed = await client.get(LOCATIONS_URL)
    assert listed.json() == []


@pytest.mark.asyncio
async def test_delete_unknown_alias_returns_404_listing_known_aliases(
    client: httpx.AsyncClient,
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)

    resp = await client.delete(f"{LOCATIONS_URL}/work")

    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "home" in resp.json()["detail"]
    listed = await client.get(LOCATIONS_URL)
    assert [loc["alias"] for loc in listed.json()] == ["home"]


@pytest.mark.asyncio
async def test_invalid_coordinates_are_rejected_when_creating_location(
    client: httpx.AsyncClient,
) -> None:
    resp = await client.post(LOCATIONS_URL, json={**HOME, "lat": 999.0})
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.parametrize(
    "alias",
    [
        (""),  # empty
        ("a" * 51),  # too long
    ],
)
@pytest.mark.asyncio
async def test_invalid_alias_is_rejected_when_creating_location(
    alias: str, client: httpx.AsyncClient
) -> None:
    resp = await client.post(LOCATIONS_URL, json={**HOME, "alias": alias})
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.parametrize(
    "stop_id",
    [
        (""),  # empty
        ("a" * 26),  # too long
    ],
)
@pytest.mark.asyncio
async def test_invalid_stop_id_is_rejected_when_creating_location(
    stop_id: str, client: httpx.AsyncClient
) -> None:
    resp = await client.post(LOCATIONS_URL, json={**HOME, "stop_id": stop_id})
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_unknown_alias_returns_404_listing_known_aliases_(
    client: httpx.AsyncClient,
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    resp = await client.get(WEATHER_URL + "work")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "home" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_upstream_failure_returns_502(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(
        services, "fetch_weather", AsyncMock(side_effect=UpstreamUnavailable("down"))
    )
    resp = await client.get(WEATHER_URL + "home")
    assert resp.status_code == HTTPStatus.BAD_GATEWAY


@pytest.mark.asyncio
async def test_departures_pass_saved_stop_and_count(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    fake = AsyncMock(return_value=[])
    monkeypatch.setattr(services, "fetch_departures", fake)

    resp = await client.get(DEPARTURES_URL + "home", params={"count": 3})

    assert resp.status_code == HTTPStatus.OK
    assert resp.json() == []
    fake.assert_awaited_once_with(ANY, "HSL:1", 3)


@pytest.mark.asyncio
async def test_briefing_combines_departures_and_weather(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(services, "fetch_departures", AsyncMock(return_value=[]))
    monkeypatch.setattr(services, "fetch_weather", AsyncMock(return_value=WEATHER))

    resp = await client.get(BRIEFING_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    body = resp.json()
    assert body["alias"] == "home"
    assert body["departures"] == []
    assert body["weather"]["description"] == "slight snow"


@pytest.mark.asyncio
async def test_saving_existing_alias_updates_location(
    client: httpx.AsyncClient,
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    await client.post(LOCATIONS_URL, json={**HOME, "lat": 61.0})

    listed = await client.get(LOCATIONS_URL)
    assert len(listed.json()) == 1
    assert listed.json()[0]["lat"] == 61.0


@pytest.mark.asyncio
async def test_weather_returns_saved_location_weather(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    fake = AsyncMock(return_value=WEATHER)
    monkeypatch.setattr(services, "fetch_weather", fake)

    resp = await client.get(WEATHER_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    assert resp.json()["temp_c"] == -5.7
    assert resp.json()["description"] == "slight snow"
    fake.assert_awaited_once_with(ANY, 60.2, 24.8)


@pytest.mark.asyncio
async def test_weather_unknown_alias_returns_404(client: httpx.AsyncClient) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    resp = await client.get(WEATHER_URL + "work")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "home" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_departures_default_count_is_five(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    fake = AsyncMock(return_value=[])
    monkeypatch.setattr(services, "fetch_departures", fake)

    resp = await client.get(DEPARTURES_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    fake.assert_awaited_once_with(ANY, "HSL:1", 5)


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, 11])
async def test_departures_count_out_of_range_is_rejected(
    count: int, client: httpx.AsyncClient
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    resp = await client.get(DEPARTURES_URL + "home", params={"count": count})
    assert resp.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_departures_count_up_to_max_is_accepted(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    fake = AsyncMock(return_value=[])
    monkeypatch.setattr(services, "fetch_departures", fake)
    resp = await client.get(DEPARTURES_URL + "home", params={"count": 10})
    assert resp.status_code == HTTPStatus.OK


@pytest.mark.asyncio
async def test_departures_unknown_alias_returns_404(client: httpx.AsyncClient) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    resp = await client.get(DEPARTURES_URL + "work")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "home" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_departures_upstream_failure_returns_502(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(
        services, "fetch_departures", AsyncMock(side_effect=UpstreamUnavailable("down"))
    )
    resp = await client.get(DEPARTURES_URL + "home")
    assert resp.status_code == HTTPStatus.BAD_GATEWAY


@pytest.mark.asyncio
async def test_departures_unknown_stop_returns_404(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(
        services, "fetch_departures", AsyncMock(side_effect=StopNotFound("HSL:1"))
    )
    resp = await client.get(DEPARTURES_URL + "home")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "HSL:1" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_briefing_unknown_alias_returns_404(client: httpx.AsyncClient) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    resp = await client.get(BRIEFING_URL + "work")
    assert resp.status_code == HTTPStatus.NOT_FOUND
    assert "home" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_briefing_upstream_failure_returns_502(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(
        services, "fetch_departures", AsyncMock(side_effect=UpstreamUnavailable("down"))
    )
    monkeypatch.setattr(services, "fetch_weather", AsyncMock(return_value=WEATHER))
    resp = await client.get(BRIEFING_URL + "home")
    assert resp.status_code == HTTPStatus.BAD_GATEWAY


@pytest.mark.asyncio
async def test_departures_send_subscription_key_upstream(
    client: httpx.AsyncClient,
    respx_mock: respx.MockRouter,
    digitransit_response: dict,
) -> None:
    """Regression: the app's own Digitransit client must send the key, or the API returns 401."""
    await client.post(LOCATIONS_URL, json=HOME)
    route = respx_mock.post(DIGITRANSIT_URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=digitransit_response)
    )

    resp = await client.get(DEPARTURES_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    sent = route.calls.last.request.headers["digitransit-subscription-key"]
    assert sent == settings.digitransit_api_key


@pytest.mark.asyncio
async def test_weather_does_not_send_subscription_key(
    client: httpx.AsyncClient,
    respx_mock: respx.MockRouter,
    open_meteo_response: dict,
) -> None:
    """The keyless Open-Meteo client must not leak the Digitransit key."""
    await client.post(LOCATIONS_URL, json=HOME)
    route = respx_mock.get(OPEN_METEO_URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json=open_meteo_response)
    )

    resp = await client.get(WEATHER_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    assert "digitransit-subscription-key" not in route.calls.last.request.headers


@pytest.mark.asyncio
async def test_briefing_includes_generated_at(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.post(LOCATIONS_URL, json=HOME)
    monkeypatch.setattr(services, "fetch_departures", AsyncMock(return_value=[]))
    monkeypatch.setattr(services, "fetch_weather", AsyncMock(return_value=WEATHER))

    resp = await client.get(BRIEFING_URL + "home")

    assert resp.status_code == HTTPStatus.OK
    assert resp.json()["generated_at"]
