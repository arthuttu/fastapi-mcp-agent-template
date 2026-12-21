"""Bearer-token authentication, shared by the REST API and the MCP endpoint.

One shared token is enough for one service called by one agent. Users and OAuth are out of
scope; see README "Deliberately not built".
"""

import hmac
import json
from typing import Annotated, Final

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.types import ASGIApp, Receive, Scope, Send

UNAUTHORIZED_DETAIL: Final[str] = "Missing or invalid bearer token"

# auto_error=False lets the dependency below return one consistent 401. The scheme is still
# published in OpenAPI, so the Swagger "Authorize" button works.
_bearer_scheme = HTTPBearer(
    auto_error=False,
    description="The AUTH_TOKEN value from the server's .env file.",
)


def tokens_match(candidate: str, expected: str) -> bool:
    """Compare tokens"""
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


async def require_api_token(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
) -> None:
    """Dependency for the REST routes. Open when the app has no AUTH_TOKEN (local development)."""
    expected: str | None = request.app.state.auth_token
    if expected is None:
        return
    if credentials is None or not tokens_match(credentials.credentials, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=UNAUTHORIZED_DETAIL,
            headers={"WWW-Authenticate": "Bearer"},
        )


def _bearer_token_from_scope(scope: Scope) -> str | None:
    """Return the token from an Authorization: Bearer header, or None if absent or another scheme."""
    for name, value in scope["headers"]:
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            return token.strip() if scheme.lower() == "bearer" else None
    return None


class BearerAuthMiddleware:
    """Raw ASGI check for the mounted MCP app, which is not a FastAPI route.

    Non-HTTP scopes (lifespan) pass through unchanged.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self._expected = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = _bearer_token_from_scope(scope)
        if supplied is not None and tokens_match(supplied, self._expected):
            await self.app(scope, receive, send)
            return

        await _reject(send)


async def _reject(send: Send) -> None:
    body = json.dumps({"detail": UNAUTHORIZED_DETAIL}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status.HTTP_401_UNAUTHORIZED,
            "headers": [
                (b"content-type", b"application/json"),
                (b"www-authenticate", b"Bearer"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
