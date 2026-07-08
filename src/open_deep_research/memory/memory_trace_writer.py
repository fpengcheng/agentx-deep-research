"""Artifact writers for evidence canonicalization and contradiction memory traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_evidence_canonicalization_trace(
    trace_rows: list[dict[str, Any]],
    output_path: str,
) -> Path:
    """Write placeholder canonicalization trace rows for v2 artifact completeness."""

    return _write_json(Path(output_path), trace_rows)


def write_contradiction_memory_trace(
    trace_rows: list[dict[str, Any]],
    output_path: str,
) -> Path:
    """Write placeholder contradiction-memory trace rows for v2 artifact completeness."""

    return _write_json(Path(output_path), trace_rows)
