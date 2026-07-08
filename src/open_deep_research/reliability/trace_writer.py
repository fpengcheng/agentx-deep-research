"""Artifact writers for provider reliability traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _normalize(payload: Any) -> Any:
    if hasattr(payload, "to_dict"):
        return payload.to_dict()
    if isinstance(payload, list):
        return [_normalize(item) for item in payload]
    return payload


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_normalize(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def write_provider_health_trace(trace_rows: list[Any], output_path: str) -> Path:
    """Write provider health trace rows."""

    return _write_json(Path(output_path), trace_rows)


def write_provider_error_trace(trace_rows: list[Any], output_path: str) -> Path:
    """Write provider error trace rows."""

    return _write_json(Path(output_path), trace_rows)


def write_fallback_trace(trace_rows: list[Any], output_path: str) -> Path:
    """Write source-family fallback trace rows."""

    return _write_json(Path(output_path), trace_rows)
