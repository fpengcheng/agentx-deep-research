"""Deterministic evidence sufficiency checks for RAG traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from open_deep_research.evidence.source_gate import is_evidence_row_writer_eligible

SufficiencyLabel = Literal["sufficient", "weak", "missing", "contradicted"]


@dataclass
class SufficiencyResult:
    """Task-level evidence sufficiency result."""

    label: SufficiencyLabel
    reason: str
    evidence_count: int
    independent_document_count: int
    source_constraint_violation_count: int = 0
    low_content_count: int = 0
    selected_chunk_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_task_sufficiency(
    *,
    evidence_rows: list[dict[str, Any]],
    min_evidence_count: int = 1,
    min_independent_documents: int = 1,
    high_risk: bool = False,
) -> SufficiencyResult:
    """Judge whether selected writer evidence is enough for a task."""

    eligible_rows = [row for row in evidence_rows if is_evidence_row_writer_eligible(row)]
    violation_count = len(evidence_rows) - len(eligible_rows)
    low_content_count = len(
        [
            row
            for row in evidence_rows
            if isinstance(row.get("metadata"), dict) and row["metadata"].get("low_content")
        ]
    )
    selected_chunk_ids = [
        str(row["metadata"]["chunk_id"])
        for row in eligible_rows
        if isinstance(row.get("metadata"), dict) and row["metadata"].get("chunk_id")
    ]
    independent_documents = _independent_documents(eligible_rows)
    required_documents = max(
        min_independent_documents,
        2 if high_risk else min_independent_documents,
    )

    if not eligible_rows:
        return SufficiencyResult(
            label="missing",
            reason="No writer-eligible evidence is available.",
            evidence_count=0,
            independent_document_count=0,
            source_constraint_violation_count=violation_count,
            low_content_count=low_content_count,
            selected_chunk_ids=selected_chunk_ids,
        )
    if len(eligible_rows) < min_evidence_count:
        return SufficiencyResult(
            label="weak",
            reason=f"Only {len(eligible_rows)} eligible evidence rows; requires {min_evidence_count}.",
            evidence_count=len(eligible_rows),
            independent_document_count=len(independent_documents),
            source_constraint_violation_count=violation_count,
            low_content_count=low_content_count,
            selected_chunk_ids=selected_chunk_ids,
        )
    if len(independent_documents) < required_documents:
        return SufficiencyResult(
            label="weak",
            reason=(
                f"Only {len(independent_documents)} independent documents; "
                f"requires {required_documents}."
            ),
            evidence_count=len(eligible_rows),
            independent_document_count=len(independent_documents),
            source_constraint_violation_count=violation_count,
            low_content_count=low_content_count,
            selected_chunk_ids=selected_chunk_ids,
        )
    return SufficiencyResult(
        label="sufficient",
        reason="Writer evidence meets minimum count and independence requirements.",
        evidence_count=len(eligible_rows),
        independent_document_count=len(independent_documents),
        source_constraint_violation_count=violation_count,
        low_content_count=low_content_count,
        selected_chunk_ids=selected_chunk_ids,
    )


def _independent_documents(evidence_rows: list[dict[str, Any]]) -> set[str]:
    documents: set[str] = set()
    for row in evidence_rows:
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        document_key = (
            metadata.get("document_id")
            or metadata.get("canonical_url")
            or row.get("source_url")
            or row.get("title")
        )
        if document_key:
            documents.add(str(document_key))
    return documents
