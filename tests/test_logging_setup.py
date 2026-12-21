"""JSON log formatter: each record is one JSON object with the request ID and extra fields."""

import json
import logging
import sys

from commute.logging_setup import JsonFormatter, request_id_var


def _record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        name="commute.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_output_is_one_json_object_with_standard_fields() -> None:
    line = JsonFormatter().format(_record("hello"))
    payload = json.loads(line)
    assert payload["level"] == "INFO"
    assert payload["logger"] == "commute.test"
    assert payload["message"] == "hello"
    assert "ts" in payload
    assert "\n" not in line


def test_request_id_from_context_is_included() -> None:
    token = request_id_var.set("req-42")
    try:
        payload = json.loads(JsonFormatter().format(_record("inside request")))
    finally:
        request_id_var.reset(token)
    assert payload["request_id"] == "req-42"


def test_request_id_is_dash_outside_a_request() -> None:
    payload = json.loads(JsonFormatter().format(_record("startup")))
    assert payload["request_id"] == "-"


def test_extra_fields_are_copied_into_the_payload() -> None:
    payload = json.loads(
        JsonFormatter().format(_record("finished", status=200, path="/health"))
    )
    assert payload["status"] == 200
    assert payload["path"] == "/health"


def test_exception_traceback_is_included() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = _record("failed")
        record.exc_info = sys.exc_info()
    payload = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in payload["exc_info"]
