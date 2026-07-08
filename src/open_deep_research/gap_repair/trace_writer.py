"""Artifact writers for gap repair."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from open_deep_research.gap_repair.schemas import GapRepairSummary


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_gap_retrieval_trace(trace_rows: list[dict[str, Any]], output_path: str) -> Path:
    """Write per-repair retrieval traces."""

    return _write_json(Path(output_path), trace_rows)


def write_gap_repair_summary(summary: GapRepairSummary, output_path: str) -> Path:
    """Write aggregate gap repair summary."""

    return _write_json(Path(output_path), summary.to_dict())
