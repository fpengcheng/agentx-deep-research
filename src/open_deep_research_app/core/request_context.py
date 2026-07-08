"""Per-request context helpers for logging and diagnostics."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_REQUEST_ID: ContextVar[str | None] = ContextVar("request_id", default=None)


def set_request_id(request_id: str | None) -> None:
    _REQUEST_ID.set(request_id)


def get_request_id() -> str | None:
    return _REQUEST_ID.get()


def request_log_extra(**fields: Any) -> dict[str, Any]:
    request_id = get_request_id()
    payload = dict(fields)
    if request_id is not None:
        payload["request_id"] = request_id
    return payload
