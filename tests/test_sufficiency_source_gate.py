import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    check_task_sufficiency,
    compress_evidence,
    explain_chunk_writer_eligibility,
    is_chunk_writer_eligible,
)
from open_deep_research.evidence.source_gate import SourceGateRejectReason
from open_deep_research.writer import render_chunk_citations


def _document(**overrides) -> DocumentRecord:
    payload = {
        "document_id": "DOC_GATE",
        "canonical_url": "https://example.com/gate",
        "original_url": "https://example.com/gate",
        "title": "Gate Source",
        "domain": "example.com",
        "source_family": "official_doc",
        "fetched_at": "2026-06-08T00:00:00+00:00",
        "content_type": "text/plain",
        "content_hash": "hash-gate-doc",
        "parser_version": "test",
    }
    payload.update(overrides)
    return DocumentRecord(**payload)


def _chunk(**overrides) -> EvidenceChunkRecord:
    payload = {
        "chunk_id": "DOC_GATE_C0000_abc",
        "document_id": "DOC_GATE",
        "text": "A compliant full-text chunk can enter writer context.",
        "token_count": 8,
        "chunk_hash": "hash-gate-chunk",
        "created_at": "2026-06-08T00:00:00+00:00",
    }
    payload.update(overrides)
    return EvidenceChunkRecord(**payload)


def test_source_gate_blocks_explicit_low_score_and_low_content():
    chunk = _chunk()
    assert is_chunk_writer_eligible(chunk=chunk, document=_document())
    assert not is_chunk_writer_eligible(
        chunk=chunk,
        document=_document(source_constraint_score=0.2),
    )
    assert not is_chunk_writer_eligible(
        chunk=_chunk(metadata={"low_content": True}),
        document=_document(),
    )


def test_source_gate_allows_low_content_user_supplied_local_documents():
    assert is_chunk_writer_eligible(
        chunk=_chunk(metadata={"low_content": True}),
        document=_document(
            source_family="local",
            metadata={"low_content": True},
        ),
    )


def test_source_gate_explain_returns_reject_reason():
    decision = explain_chunk_writer_eligibility(
        chunk=_chunk(),
        document=_document(source_constraint_score=0.2),
    )

    assert decision.eligible is False
    assert decision.reason == SourceGateRejectReason.SOURCE_CONSTRAINT_SCORE_TOO_LOW.value
    assert decision.source_constraint_score == 0.2


def test_citation_renderer_rejects_source_constraint_violation(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document(
        source_constraint_score=0.1,
        metadata={"source_constraint_violation": True},
    )
    chunk = _chunk()
    store.write_document(document)
    store.write_chunks([chunk])

    result = render_chunk_citations(f"Claim [[cite:{chunk.chunk_id}]].", store=store)

    assert result.valid_marker_count == 0
    assert result.invalid_chunk_ids == [chunk.chunk_id]
    assert result.invalid_markers[0].reason == "source_gate_rejected"
    assert result.invalid_markers[0].details["reason"] == "source_constraint_violation"
    assert "[citation missing]" in result.rendered_text


def test_citation_renderer_reports_malformed_marker_and_no_marker_rate(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))

    no_marker = render_chunk_citations("Claim without chunk citation.", store=store)
    malformed = render_chunk_citations("Claim [[cite:]].", store=store)
    duplicate = render_chunk_citations("Claim [[cite:CHUNK_A,CHUNK_A]].", store=store)

    assert no_marker.marker_count == 0
    assert no_marker.citation_validity_rate is None
    assert malformed.marker_count == 1
    assert malformed.valid_marker_count == 0
    assert malformed.invalid_marker_count == 1
    assert malformed.invalid_markers[0].reason == "malformed_marker"
    assert duplicate.invalid_markers[0].reason == "duplicate_marker"


@pytest.mark.asyncio
async def test_compress_evidence_filters_low_source_constraint_rows(tmp_path):
    del tmp_path
    config = Configuration.from_runnable_config(
        {"configurable": {"embedding_provider": "mock", "embedding_fallback_provider": "mock"}}
    )
    rows = [
        {
            "id": 1,
            "chunk_text": "Good evidence explains compliant source constraints.",
            "summary": "Good evidence",
            "title": "Good",
            "source_url": "https://example.com/good",
            "metadata": {"source_constraint_score": 1.0},
        },
        {
            "id": 2,
            "chunk_text": "Bad evidence should not be selected.",
            "summary": "Bad evidence",
            "title": "Bad",
            "source_url": "https://example.com/bad",
            "metadata": {"source_constraint_score": 0.2},
        },
    ]

    selected, compression = await compress_evidence(
        configurable=config,
        task_id="T_GATE",
        query="compliant source constraints",
        retrieval_status="success",
        evidence_rows=rows,
        l1_top_k=2,
        l2_top_k=2,
        l3_top_k=2,
    )

    assert [row["id"] for row in selected] == [1]
    assert compression.selected_evidence_ids == [1]


def test_sufficiency_counts_independent_documents_and_violations():
    sufficient = check_task_sufficiency(
        evidence_rows=[
            {
                "source_url": "https://a.example/report",
                "metadata": {"document_id": "DOC_A", "chunk_id": "C_A"},
            },
            {
                "source_url": "https://b.example/report",
                "metadata": {"document_id": "DOC_B", "chunk_id": "C_B"},
            },
        ],
        min_independent_documents=2,
        high_risk=True,
    )
    weak = check_task_sufficiency(
        evidence_rows=[
            {
                "source_url": "https://a.example/report",
                "metadata": {"document_id": "DOC_A", "source_constraint_score": 0.2},
            }
        ],
        min_independent_documents=2,
        high_risk=True,
    )

    assert sufficient.label == "sufficient"
    assert sufficient.independent_document_count == 2
    assert weak.label == "missing"
    assert weak.source_constraint_violation_count == 1
