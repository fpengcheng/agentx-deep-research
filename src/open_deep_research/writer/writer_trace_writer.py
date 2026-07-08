"""Artifact writers for coverage-aware writer outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_final_report_coverage_map(
    coverage_map: dict[str, Any],
    output_path: str,
) -> Path:
    """Write section-to-coverage mapping artifact."""

    return _write_json(Path(output_path), coverage_map)


def write_writer_trace(writer_trace: dict[str, Any], output_path: str) -> Path:
    """Write writer trace artifact."""

    return _write_json(Path(output_path), writer_trace)
