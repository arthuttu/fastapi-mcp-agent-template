import asyncio
from collections.abc import AsyncIterator
from http import HTTPStatus

import httpx
import pytest
import pytest_asyncio

from commute.config import Settings, settings
from commute.main import create_app

TOKEN = "rest-test-token"
PROTECTED_URL = "/api/v1/locations"


@pytest.fixture(autouse=True)
def configured_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_token", TOKEN)
    monkeypatch.setattr(settings, "auth_required", False)


@pytest_asyncio.fixture(name="app_client")
async def app_client_impl(
    migrated_database_url: str, clean_db: None
) -> AsyncIterator[httpx.AsyncClient]:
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
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client
    finally:
        stop.set()
        await lifespan_task


@pytest.mark.asyncio
async def test_rest_route_without_token_is_rejected(
    app_client: httpx.AsyncClient,
) -> None:
    resp = await app_client.get(PROTECTED_URL)
    assert resp.status_code == HTTPStatus.UNAUTHORIZED
    assert resp.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header",
    [
        f"Bearer wrong-{TOKEN}",
        f"Basic {TOKEN}",
        f"Bearer {TOKEN}x",
        "Bearer ",
    ],
    ids=["wrong-token", "wrong-scheme", "token-with-suffix", "empty-token"],
)
async def test_rest_route_with_invalid_token_is_rejected(
    app_client: httpx.AsyncClient, header: str
) -> None:
    resp = await app_client.get(PROTECTED_URL, headers={"Authorization": header})
    assert resp.status_code == HTTPStatus.UNAUTHORIZED


@pytest.mark.asyncio
async def test_rest_route_with_valid_token_is_allowed(
    app_client: httpx.AsyncClient,
) -> None:
    resp = await app_client.get(
        PROTECTED_URL, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    # Auth passed and the route ran, so the response is not 401.
    assert resp.status_code == HTTPStatus.OK


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/health", "/docs"])
async def test_health_stays_open_without_a_token(
    app_client: httpx.AsyncClient, path: str
) -> None:
    resp = await app_client.get(path)
    assert resp.status_code == HTTPStatus.OK


@pytest.mark.asyncio
async def test_docs_stay_open_without_a_token(app_client: httpx.AsyncClient) -> None:
    resp = await app_client.get("/docs")
    assert resp.status_code == HTTPStatus.OK


@pytest.mark.asyncio
async def test_openapi_publishes_the_bearer_scheme(
    app_client: httpx.AsyncClient,
) -> None:
    """Without this, Swagger's Authorize button does not appear and the docs are unusable."""
    schema = (await app_client.get("/openapi.json")).json()
    assert "HTTPBearer" in schema["components"]["securitySchemes"]


def test_auth_required_refuses_to_start_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "auth_token", None)
    monkeypatch.setattr(settings, "auth_required", True)
    with pytest.raises(RuntimeError, match="AUTH_TOKEN is not set"):
        create_app("postgresql+psycopg://placeholder@localhost:5432/placeholder")


def test_empty_token_string_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty AUTH_TOKEN= line in .env must not become an accepted empty token."""
    monkeypatch.setenv("AUTH_TOKEN", "")
    monkeypatch.setenv("DIGITRANSIT_API_KEY", "x")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://placeholder@localhost/x")
    assert Settings().auth_token is None
