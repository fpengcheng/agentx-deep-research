"""Canonical JSON serialization and content hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

try:
    from langchain_core.messages import BaseMessage, message_to_dict
except ImportError:  # pragma: no cover
    BaseMessage = None  # type: ignore[assignment]
    message_to_dict = None  # type: ignore[assignment]


def _json_default(value: Any) -> Any:
    if BaseMessage is not None and isinstance(value, BaseMessage):
        return message_to_dict(value) if message_to_dict is not None else str(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "dict"):
        return value.dict()
    return str(value)


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_default,
    )


def calculate_artifact_checksum(content: str) -> str:
    if not content:
        return ""
    return hashlib.sha256(
        canonical_json(content).encode("utf-8")
    ).hexdigest()


def json_dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=_json_default)


def json_load(text: str) -> Any:
    return json.loads(text) if text else {}
