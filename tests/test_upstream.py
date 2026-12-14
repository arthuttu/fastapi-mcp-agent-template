from http import HTTPMethod, HTTPStatus

import httpx
import pytest
import respx

from commute.clients.upstream import request_json
from commute.errors import (
    UpstreamAuthError,
    UpstreamBadResponse,
    UpstreamUnavailable,
)

URL = "https://example.test/data"


@pytest.mark.asyncio
async def test_successful_call(
    respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, json={"key": "value"})
    )
    body = await request_json(
        async_client, HTTPMethod.GET, URL, "mock-service", params={"key1": 1}
    )
    assert body == {"key": "value"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code", [(HTTPStatus.UNAUTHORIZED), (HTTPStatus.FORBIDDEN)]
)
async def test_auth_error_is_not_retried(
    status_code, respx_mock: respx.MockRouter, async_client: httpx.AsyncClient
) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(status_code))
    with pytest.raises(UpstreamAuthError):
        await request_json(async_client, HTTPMethod.GET, URL, "mock-service", params={})
    assert route.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code", [HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.INTERNAL_SERVER_ERROR]
)
async def test_unavailable_error_gives_up_after_retries(
    status_code,
    limit_attempts,
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
) -> None:
    limit_attempts(3)
    route = respx_mock.get(URL).mock(return_value=httpx.Response(status_code))
    with pytest.raises(UpstreamUnavailable):
        await request_json(async_client, HTTPMethod.GET, URL, "mock-service", params={})
    assert route.call_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code, exception",
    [
        (HTTPStatus.NOT_FOUND, UpstreamBadResponse),
        (HTTPStatus.IM_A_TEAPOT, UpstreamBadResponse),
    ],
)
async def test_client_error_is_not_retried(
    status_code,
    exception,
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(status_code))
    with pytest.raises(exception):
        await request_json(async_client, HTTPMethod.GET, URL, "mock-service", params={})
    assert route.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError,
        httpx.ConnectTimeout,
        httpx.ReadTimeout,
        httpx.RemoteProtocolError,
    ],
)
async def test_transport_error_becomes_unavailable(
    error,
    limit_attempts,
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
) -> None:
    limit_attempts(1)
    route = respx_mock.get(URL).mock(side_effect=error("network down"))
    with pytest.raises(UpstreamUnavailable):
        await request_json(async_client, HTTPMethod.GET, URL, "mock-service", params={})
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_unparsable_response_body_is_not_retried(
    respx_mock: respx.MockRouter,
    async_client: httpx.AsyncClient,
) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(HTTPStatus.OK, content="foo")
    )
    with pytest.raises(UpstreamBadResponse):
        await request_json(async_client, HTTPMethod.GET, URL, "mock-service", params={})
    assert route.call_count == 1
