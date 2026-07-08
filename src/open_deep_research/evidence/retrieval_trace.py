"""Trace writers and evidence summary helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from open_deep_research.evidence.quality import build_evidence_summary_by_task


def write_retrieval_trace(trace_rows: list[dict[str, Any]], output_path: str) -> None:
    """Write retrieval trace rows as formatted JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(trace_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def build_evidence_summary(
    task_outputs: dict[str, dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build aggregated evidence-quality counts for artifact export."""

    failed_retrieval_tasks = [
        task_id
        for task_id, output in task_outputs.items()
        if output.get("task_type") != "synthesis"
        and output.get("retrieval_status") == "failed"
    ]
    return {
        "total_evidence": len(evidence_rows),
        "high_quality": len(
            [row for row in evidence_rows if row.get("evidence_quality") == "high"]
        ),
        "medium_quality": len(
            [row for row in evidence_rows if row.get("evidence_quality") == "medium"]
        ),
        "low_quality": len(
            [row for row in evidence_rows if row.get("evidence_quality") == "low"]
        ),
        "none_quality": len(
            [row for row in evidence_rows if row.get("evidence_quality") == "none"]
        ),
        "selected_for_writer": len(
            [row for row in evidence_rows if bool(row.get("selected_for_writer"))]
        ),
        "failed_retrieval_tasks": failed_retrieval_tasks,
        "by_task": build_evidence_summary_by_task(evidence_rows),
    }


def write_evidence_summary(summary: dict[str, Any], output_path: str) -> None:
    """Write evidence summary as JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
