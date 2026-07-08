from datetime import UTC, datetime

from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord
from open_deep_research.evidence.source_gate import (
    SourceGateRejectReason,
    explain_chunk_writer_eligibility,
    explain_evidence_row_writer_eligibility,
)
from open_deep_research.retrieval import SourceRequirement


def _document(
    document_id: str = "DOC_SOURCE_GATE",
    *,
    source_family: str = "peer_reviewed_journal",
    source_constraint_score: float = 1.0,
    metadata: dict | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family=source_family,
        fetched_at=datetime.now(UTC).isoformat(),
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        source_constraint_score=source_constraint_score,
        metadata=metadata or {},
    )


def _chunk(
    chunk_id: str = "CHUNK_SOURCE_GATE",
    *,
    document_id: str = "DOC_SOURCE_GATE",
    metadata: dict | None = None,
) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text="Source gate decisions must preserve rejection reasons.",
        token_count=8,
        chunk_hash=f"hash-{chunk_id}",
        created_at=datetime.now(UTC).isoformat(),
        metadata=metadata or {},
    )


def test_chunk_source_gate_explains_all_writer_rejection_reasons():
    chunk = _chunk()

    cases = [
        (
            "missing_document",
            None,
            chunk,
            None,
            SourceGateRejectReason.MISSING_DOCUMENT.value,
        ),
        (
            "document_low_content",
            _document(metadata={"low_content": True}),
            chunk,
            None,
            SourceGateRejectReason.DOCUMENT_LOW_CONTENT.value,
        ),
        (
            "chunk_low_content",
            _document(),
            _chunk(metadata={"low_content": True}),
            None,
            SourceGateRejectReason.LOW_CONTENT.value,
        ),
        (
            "source_constraint_violation",
            _document(metadata={"source_constraint_violation": True}),
            chunk,
            None,
            SourceGateRejectReason.SOURCE_CONSTRAINT_VIOLATION.value,
        ),
        (
            "source_constraint_score_too_low",
            _document(source_constraint_score=0.2),
            chunk,
            None,
            SourceGateRejectReason.SOURCE_CONSTRAINT_SCORE_TOO_LOW.value,
        ),
        (
            "source_family_not_allowed",
            _document(source_family="academic_preprint"),
            chunk,
            SourceRequirement(require_peer_reviewed=True),
            SourceGateRejectReason.SOURCE_FAMILY_NOT_ALLOWED.value,
        ),
    ]

    for label, document, case_chunk, requirement, expected_reason in cases:
        decision = explain_chunk_writer_eligibility(
            chunk=case_chunk,
            document=document,
            source_requirement=requirement,
        )

        assert decision.eligible is False, label
        assert decision.reason == expected_reason, label
        assert decision.metadata["chunk_id"] == case_chunk.chunk_id


def test_source_gate_accepts_eligible_chunk_and_legacy_row():
    chunk_decision = explain_chunk_writer_eligibility(
        chunk=_chunk(),
        document=_document(),
        source_requirement=SourceRequirement(require_peer_reviewed=True),
    )
    row_decision = explain_evidence_row_writer_eligibility(
        {
            "id": 12,
            "metadata": {
                "source_family": "peer_reviewed_journal",
                "source_constraint_score": 0.9,
            },
        }
    )

    assert chunk_decision.eligible is True
    assert chunk_decision.reason is None
    assert row_decision.eligible is True
    assert row_decision.reason is None
