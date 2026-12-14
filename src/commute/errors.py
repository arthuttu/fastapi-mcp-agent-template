"""Errors raised by the data clients.

Upstream errors describe the external service, not the caller. The API layer
maps them to 503 or 502, and the MCP layer turns them into readable messages.
"""


class UpstreamError(Exception):
    """Base class for failures talking to an external service."""


class UpstreamUnavailable(UpstreamError):
    """Transient failure (network, timeout, 429, 5xx). Safe to retry."""


class UpstreamAuthError(UpstreamError):
    """The API key was rejected. Retrying will not help."""


class UpstreamBadResponse(UpstreamError):
    """The response does not match what we expect."""


class StopNotFound(Exception):
    """The requested stop ID does not exist. A caller error, not an outage."""

    def __init__(self, stop_id: str) -> None:
        super().__init__(f"Stop {stop_id!r} not found")
        self.stop_id = stop_id
