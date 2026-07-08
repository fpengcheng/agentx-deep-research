"""Helpers for reading AgentX artifact files and payloads."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_json_file(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    try:
        if not path.exists() or not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def read_first_json(
    *,
    filename: str,
    trace_dir: str | Path | None = None,
    artifact_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    for base in (trace_dir, artifact_dir):
        if not base:
            continue
        payload = read_json_file(Path(base) / filename)
        if payload is not None:
            return payload
    return None


def list_file_names(*dirs: str | Path | None) -> set[str]:
    names: set[str] = set()
    for directory in dirs:
        if not directory:
            continue
        base = Path(directory)
        if not base.exists() or not base.is_dir():
            continue
        for path in base.iterdir():
            if path.is_file():
                names.add(path.name)
    return names

