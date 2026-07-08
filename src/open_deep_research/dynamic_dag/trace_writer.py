"""Artifact writers for DynamicResearchDAG."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json_artifact(payload: Any, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def append_json_artifact(payload: list[Any], output_path: str | Path) -> Path:
    return write_json_artifact(payload, output_path)

