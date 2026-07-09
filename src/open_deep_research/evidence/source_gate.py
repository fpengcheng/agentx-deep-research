"""Source-constraint gates for document-backed evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from open_deep_research.evidence.document_models import DocumentRecord, EvidenceChunkRecord

if TYPE_CHECKING:
    from open_deep_research.retrieval.source_policy import SourceRequirement

MIN_SOURCE_CONSTRAINT_SCORE = 0.5


class SourceGateRejectReason(StrEnum):
    """Reasons a source/chunk can be rejected before writer context."""

    LOW_CONTENT = "low_content"
    DOCUMENT_LOW_CONTENT = "document_low_content"
    SOURCE_CONSTRAINT_VIOLATION = "source_constraint_violation"
    SOURCE_CONSTRAINT_SCORE_TOO_LOW = "source_constraint_score_too_low"
    SOURCE_FAMILY_NOT_ALLOWED = "source_family_not_allowed"
    MISSING_DOCUMENT = "missing_document"
    MISSING_METADATA = "missing_metadata"
    NOT_CLAIM_BINDABLE = "not_claim_bindable"


@dataclass
class SourceGateDecision:
    """Structured explanation for writer eligibility."""

    eligible: bool
    reason: str | None
    source_family: str | None
    source_constraint_score: float | None
    low_content: bool
    source_constraint_violation: bool
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def effective_source_constraint_score(document: DocumentRecord) -> float:
    """Return source-constraint score, treating unscored sources as allowed."""

    metadata_score = document.metadata.get("source_constraint_score")
    if isinstance(metadata_score, int | float):
        return float(metadata_score)
    if document.source_constraint_score > 0:
        return document.source_constraint_score
    if document.metadata.get("source_constraint_violation"):
        return 0.0
    return 1.0


def _is_user_supplied_source(document: DocumentRecord) -> bool:
    return document.source_family in {"local", "local_file"}


def is_chunk_writer_eligible(
    *,
    chunk: EvidenceChunkRecord,
    document: DocumentRecord,
    min_source_constraint_score: float = MIN_SOURCE_CONSTRAINT_SCORE,
) -> bool:
    """Return whether a chunk may enter writer context."""

    return explain_chunk_writer_eligibility(
        chunk=chunk,
        document=document,
        min_source_constraint_score=min_source_constraint_score,
    ).eligible


def explain_chunk_writer_eligibility(
    *,
    chunk: EvidenceChunkRecord,
    document: DocumentRecord | None,
    source_requirement: SourceRequirement | None = None,
    min_source_constraint_score: float = MIN_SOURCE_CONSTRAINT_SCORE,
) -> SourceGateDecision:
    """Return structured writer-eligibility details for a document-backed chunk."""

    if document is None:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.MISSING_DOCUMENT.value,
            source_family=None,
            source_constraint_score=None,
            low_content=False,
            source_constraint_violation=False,
            metadata={"chunk_id": chunk.chunk_id},
        )
    source_metadata = chunk.metadata.get("source_metadata")
    low_content = bool(
        (isinstance(source_metadata, dict) and source_metadata.get("low_content"))
        or chunk.metadata.get("low_content")
        or (isinstance(source_metadata, dict) and source_metadata.get("document_low_content"))
        or document.metadata.get("low_content")
    )
    document_low_content = bool(document.metadata.get("low_content"))
    user_supplied_source = _is_user_supplied_source(document)
    violation = bool(document.metadata.get("source_constraint_violation"))
    score = effective_source_constraint_score(document)
    metadata = {
        "chunk_id": chunk.chunk_id,
        "document_id": document.document_id,
        "source_metadata_present": isinstance(source_metadata, dict),
    }
    if document_low_content and not user_supplied_source:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.DOCUMENT_LOW_CONTENT.value,
            source_family=document.source_family,
            source_constraint_score=score,
            low_content=True,
            source_constraint_violation=violation,
            metadata=metadata,
        )
    if low_content and not user_supplied_source:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.LOW_CONTENT.value,
            source_family=document.source_family,
            source_constraint_score=score,
            low_content=True,
            source_constraint_violation=violation,
            metadata=metadata,
        )
    if violation:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.SOURCE_CONSTRAINT_VIOLATION.value,
            source_family=document.source_family,
            source_constraint_score=score,
            low_content=False,
            source_constraint_violation=True,
            metadata=metadata,
        )
    if score < min_source_constraint_score:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.SOURCE_CONSTRAINT_SCORE_TOO_LOW.value,
            source_family=document.source_family,
            source_constraint_score=score,
            low_content=False,
            source_constraint_violation=False,
            metadata=metadata,
        )
    if source_requirement is not None:
        from open_deep_research.retrieval.source_policy import (
            document_matches_source_requirement,
        )

        source_matches_requirement = document_matches_source_requirement(
            document,
            source_requirement,
        )
    else:
        source_matches_requirement = True
    if not source_matches_requirement:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.SOURCE_FAMILY_NOT_ALLOWED.value,
            source_family=document.source_family,
            source_constraint_score=score,
            low_content=False,
            source_constraint_violation=False,
            metadata=metadata,
        )
    return SourceGateDecision(
        eligible=True,
        reason=None,
        source_family=document.source_family,
        source_constraint_score=score,
        low_content=False,
        source_constraint_violation=False,
        metadata=metadata,
    )


def is_evidence_row_writer_eligible(
    row: dict[str, Any],
    *,
    min_source_constraint_score: float = MIN_SOURCE_CONSTRAINT_SCORE,
) -> bool:
    """Return whether a legacy evidence row may be selected for writer context."""

    decision = explain_evidence_row_writer_eligibility(
        row,
        min_source_constraint_score=min_source_constraint_score,
    )
    return decision.eligible


def explain_evidence_row_writer_eligibility(
    row: dict[str, Any],
    *,
    min_source_constraint_score: float = MIN_SOURCE_CONSTRAINT_SCORE,
) -> SourceGateDecision:
    """Return structured writer-eligibility details for a legacy evidence row."""

    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    if not metadata:
        return SourceGateDecision(
            eligible=True,
            reason=None,
            source_family=None,
            source_constraint_score=None,
            low_content=False,
            source_constraint_violation=False,
            metadata={"evidence_id": row.get("id"), "metadata_present": False},
        )
    if metadata.get("claim_bindable") is False or metadata.get("citation_safe") is False:
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.NOT_CLAIM_BINDABLE.value,
            source_family=metadata.get("source_family"),
            source_constraint_score=metadata.get("source_constraint_score"),
            low_content=bool(metadata.get("low_content")),
            source_constraint_violation=False,
            metadata={"evidence_id": row.get("id"), "metadata_present": True},
        )
    if metadata.get("source_constraint_violation"):
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.SOURCE_CONSTRAINT_VIOLATION.value,
            source_family=metadata.get("source_family"),
            source_constraint_score=metadata.get("source_constraint_score"),
            low_content=bool(metadata.get("low_content")),
            source_constraint_violation=True,
            metadata={"evidence_id": row.get("id"), "metadata_present": True},
        )
    if metadata.get("low_content"):
        return SourceGateDecision(
            eligible=False,
            reason=SourceGateRejectReason.LOW_CONTENT.value,
            source_family=metadata.get("source_family"),
            source_constraint_score=metadata.get("source_constraint_score"),
            low_content=True,
            source_constraint_violation=False,
            metadata={"evidence_id": row.get("id"), "metadata_present": True},
        )
    score = metadata.get("source_constraint_score")
    if isinstance(score, int | float):
        eligible = float(score) >= min_source_constraint_score
        return SourceGateDecision(
            eligible=eligible,
            reason=None if eligible else SourceGateRejectReason.SOURCE_CONSTRAINT_SCORE_TOO_LOW.value,
            source_family=metadata.get("source_family"),
            source_constraint_score=float(score),
            low_content=False,
            source_constraint_violation=False,
            metadata={"evidence_id": row.get("id"), "metadata_present": True},
        )
    return SourceGateDecision(
        eligible=True,
        reason=None,
        source_family=metadata.get("source_family"),
        source_constraint_score=None,
        low_content=False,
        source_constraint_violation=False,
        metadata={"evidence_id": row.get("id"), "metadata_present": True},
    )
