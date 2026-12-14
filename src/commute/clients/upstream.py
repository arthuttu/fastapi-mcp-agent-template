"""Shared HTTP helper for the upstream data clients."""

from http import HTTPStatus
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_delay,
    wait_random_exponential,
)

from commute.errors import UpstreamAuthError, UpstreamBadResponse, UpstreamUnavailable


@retry(
    retry=retry_if_exception_type(UpstreamUnavailable),
    wait=wait_random_exponential(multiplier=1, max=15),
    stop=stop_after_delay(20),
    reraise=True,  # without this, tenacity raises RetryError instead of our exception
)
async def request_json(
    client: httpx.AsyncClient, method: str, url: str, service: str, **kwargs: Any
) -> Any:
    """Send one request and return the decoded JSON body.

    Retries only UpstreamUnavailable. Never put credentials in the messages.
    """
    try:
        resp = await client.request(method, url, **kwargs)
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            raise UpstreamAuthError(f"{service} rejected the credentials") from exc
        if (
            status == HTTPStatus.TOO_MANY_REQUESTS
            or status >= HTTPStatus.INTERNAL_SERVER_ERROR
        ):
            raise UpstreamUnavailable(f"{service} returned {status}") from exc
        raise UpstreamBadResponse(
            f"{service} returned unexpected status {status}"
        ) from exc
    except httpx.TransportError as exc:  # includes timeouts
        raise UpstreamUnavailable(f"Could not reach {service}") from exc

    try:
        return resp.json()
    except ValueError as exc:
        raise UpstreamBadResponse(f"{service} returned invalid JSON") from exc
