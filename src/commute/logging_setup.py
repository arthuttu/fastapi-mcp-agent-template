"""Structured JSON logging with a per-request ID.

Standard library only, so no extra dependency. Each log line is one JSON object with the
request ID from a context variable, so one request can be traced through the REST routes,
the services and the MCP tools.
"""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Final

REQUEST_ID_HEADER: Final[str] = "X-Request-ID"

# "-" outside a request, for example at startup or in a background task.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# Attributes every LogRecord has, so only extras passed via `extra=` are copied out.
_STANDARD_ATTRS: Final[frozenset[str]] = frozenset(
    vars(logging.makeLogRecord({})).keys() | {"message", "asctime", "taskName"}
)


class JsonFormatter(logging.Formatter):
    """Render each record as one JSON object on one line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    """Send all logs to stderr as JSON. Call once at startup."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
