"""Evidence-quality helpers used across storage, compression, and writing."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def _display_value(value: Any) -> str:
    """Render optional metadata values without leaking Python None."""

    return "" if value is None else str(value)


def has_usable_external_evidence(evidence: dict[str, Any]) -> bool:
    """Return whether an evidence row contains usable external source content."""

    return all(
        [
            bool(evidence.get("is_external_source")),
            bool(evidence.get("source_url")),
            bool(evidence.get("chunk_text")),
        ]
    )


def determine_initial_evidence_quality(
    *, retrieval_status: str, evidence: dict[str, Any]
) -> tuple[str, str]:
    """Assign a conservative initial quality before compression selection."""

    if retrieval_status == "failed" or not has_usable_external_evidence(evidence):
        return "none", "No usable external evidence."
    return "low", "External source exists but has not been selected by compression."


def quality_for_l2_selection(retrieval_status: str) -> str:
    """Return the quality label for MMR-selected evidence."""

    return "high" if retrieval_status == "success" else "medium"


def quality_for_writer_selection(retrieval_status: str) -> str:
    """Return the quality label for evidence that reaches writer context."""

    return "high" if retrieval_status == "success" else "medium"


def aggregate_task_evidence_quality(evidence_list: list[dict[str, Any]]) -> str:
    """Aggregate task-level evidence quality from per-evidence labels."""

    qualities = [
        str(evidence.get("evidence_quality", "none"))
        for evidence in evidence_list
        if evidence.get("evidence_quality")
    ]
    if qualities.count("high") >= 2:
        return "high"
    if "high" in qualities or "medium" in qualities:
        return "medium"
    if "low" in qualities:
        return "low"
    return "none"


def build_writer_evidence_blocks(evidence_rows: list[dict[str, Any]]) -> str:
    """Render writer-facing evidence blocks with per-evidence metadata."""

    if not evidence_rows:
        return "No structured evidence was retrieved for this task."

    sections: list[str] = []
    for row in evidence_rows:
        evidence_id = row.get("id", "?")
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        chunk_id = metadata.get("chunk_id")
        sections.extend(
            [
                f"[E{evidence_id}]",
                f"Quality: {row.get('evidence_quality', 'none')}",
                f"Quality reason: {row.get('evidence_quality_reason', '')}",
                f"Selected stage: {row.get('selected_stage', 'raw')}",
                "Selected for writer: "
                + str(bool(row.get("selected_for_writer", False))).lower(),
                f"Relevance score: {_display_value(row.get('relevance_score'))}",
                f"MMR score: {_display_value(row.get('mmr_score'))}",
                f"Title: {row.get('title', '')}",
                f"URL: {row.get('source_url', '')}",
                f"Chunk citation marker: [[cite:{chunk_id}]]" if chunk_id else "",
                f"Summary: {row.get('summary', '')}",
                "Chunk:",
                str(row.get("chunk_text", "")),
                "",
            ]
        )
    return "\n".join(sections).strip()


def build_evidence_summary_by_task(
    evidence_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Build per-task evidence counts for artifact and verifier consumption."""

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in evidence_rows:
        grouped[str(row.get("task_id", ""))].append(row)

    summary: dict[str, dict[str, Any]] = {}
    for task_id, rows in grouped.items():
        summary[task_id] = {
            "total": len(rows),
            "high": len([row for row in rows if row.get("evidence_quality") == "high"]),
            "medium": len(
                [row for row in rows if row.get("evidence_quality") == "medium"]
            ),
            "low": len([row for row in rows if row.get("evidence_quality") == "low"]),
            "none": len([row for row in rows if row.get("evidence_quality") == "none"]),
            "selected_for_writer": len(
                [row for row in rows if bool(row.get("selected_for_writer"))]
            ),
            "task_evidence_quality": aggregate_task_evidence_quality(rows),
        }
    return summary
