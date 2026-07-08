"""Contradiction-memory trace helpers."""

from __future__ import annotations

from typing import Any


def build_contradiction_memory_trace(
    *,
    coverage_trace: dict[str, Any] | None = None,
    evidence_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Collect contradicted coverage/evidence signals into a memory trace."""

    trace_rows: list[dict[str, Any]] = []
    for item in (coverage_trace or {}).get("items", []):
        if str(item.get("status", "")).lower() == "contradicted":
            trace_rows.append(
                {
                    "type": "coverage_contradiction",
                    "coverage_id": item.get("coverage_id"),
                    "evidence_ids": item.get("evidence_ids", []),
                    "gap_reason": item.get("gap_reason"),
                    "recommended_action": item.get("recommended_action"),
                }
            )

    for row in evidence_rows or []:
        metadata = row.get("metadata") or {}
        contradiction = (
            metadata.get("contradiction")
            or metadata.get("contradicts")
            or metadata.get("contradiction_group")
        )
        if contradiction:
            trace_rows.append(
                {
                    "type": "evidence_contradiction",
                    "evidence_id": row.get("id"),
                    "task_id": row.get("task_id"),
                    "coverage_ids": metadata.get("coverage_ids", []),
                    "contradiction": contradiction,
                    "source_url": row.get("source_url"),
                }
            )
    return trace_rows
