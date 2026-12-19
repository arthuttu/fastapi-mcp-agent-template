"""Bearer-token check for the MCP endpoint.

A single shared token is enough for one service called by one agent. Users and OAuth are
out of scope; see README "Scope decisions".
"""

import hmac
from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

UNAUTHORIZED: Final[int] = 401
_BEARER_PREFIX: Final[bytes] = b"bearer "


class BearerAuthMiddleware:
    """Reject HTTP requests whose Authorization header lacks the expected bearer token.

    Non-HTTP scopes (lifespan) pass through unchanged. The token comparison is
    constant-time, so response timing does not reveal how much of the token matched.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self._expected = token.encode("utf-8")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        supplied = headers.get(b"authorization", b"")
        if supplied.lower().startswith(_BEARER_PREFIX):
            candidate = supplied[len(_BEARER_PREFIX) :].strip()
            if hmac.compare_digest(candidate, self._expected):
                await self.app(scope, receive, send)
                return

        await _reject(send)


async def _reject(send: Send) -> None:
    body = b'{"detail":"Missing or invalid bearer token"}'
    await send(
        {
            "type": "http.response.start",
            "status": UNAUTHORIZED,
            "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", b"Bearer"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
