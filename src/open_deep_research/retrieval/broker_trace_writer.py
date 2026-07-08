"""Artifact writers for retrieval broker traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write_json(path: Path, payload: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_retrieval_broker_trace(
    trace_rows: list[dict[str, Any]],
    output_path: str,
) -> Path:
    """Write source-aware retrieval broker traces."""

    return _write_json(Path(output_path), trace_rows)


def write_source_routing_trace(
    trace_rows: list[dict[str, Any]],
    output_path: str,
) -> Path:
    """Write compact source-routing traces."""

    compact_rows = [
        {
            "task_id": row.get("task_id"),
            "task_type": row.get("task_type"),
            "coverage_ids": row.get("coverage_ids", []),
            "preferred_source_families": row.get("preferred_source_families", []),
            "actual_source_families": row.get("actual_source_families", []),
            "fallbacks": row.get("fallbacks", []),
            "results_by_family": row.get("results_by_family", {}),
            "provider_attempts_by_family": row.get("provider_attempts_by_family", {}),
            "memory_recall_status": (row.get("memory_recall") or {}).get(
                "recall_status"
            ),
        }
        for row in trace_rows
    ]
    return _write_json(Path(output_path), compact_rows)
