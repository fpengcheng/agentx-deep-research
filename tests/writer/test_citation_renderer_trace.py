from datetime import UTC, datetime

from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.writer.citation_renderer import render_chunk_citations


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _document(
    document_id: str,
    *,
    metadata: dict | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family="official_doc",
        fetched_at=_now(),
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        metadata=metadata or {},
    )


def _chunk(
    chunk_id: str,
    document_id: str,
    *,
    metadata: dict | None = None,
) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=f"{chunk_id} supports citation renderer traceability.",
        section_title="Citation Trace",
        page_num=3,
        char_start=10,
        char_end=80,
        token_count=7,
        chunk_hash=f"hash-{chunk_id}",
        created_at=_now(),
        metadata=metadata or {},
    )


def test_citation_renderer_trace_records_invalid_marker_reasons(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    valid_document = _document("DOC_VALID")
    rejected_document = _document(
        "DOC_REJECTED",
        metadata={"source_constraint_violation": True},
    )
    valid_chunk = _chunk("DOC_VALID_C0001", valid_document.document_id)
    rejected_chunk = _chunk("DOC_REJECTED_C0001", rejected_document.document_id)
    parent_chunk = _chunk(
        "DOC_VALID_P0001",
        valid_document.document_id,
        metadata={
            "chunk_level": "parent",
            "should_cite": False,
            "child_chunk_ids": [valid_chunk.chunk_id],
        },
    )
    store.write_document(valid_document)
    store.write_document(rejected_document)
    store.write_chunks([valid_chunk, rejected_chunk, parent_chunk])
    report = (
        f"Valid citation [[cite:{valid_chunk.chunk_id}]]. "
        "Missing citation [[cite:CHUNK_MISSING]]. "
        f"Rejected citation [[cite:{rejected_chunk.chunk_id}]]. "
        f"Parent citation [[cite:{parent_chunk.chunk_id}]]. "
        "[[cite]] [[cite:DUP,DUP]]"
    )

    result = render_chunk_citations(report, store=store)

    reasons = {marker.reason for marker in result.invalid_markers}
    assert result.marker_count == 6
    assert result.valid_marker_count == 2
    assert result.invalid_marker_count == 4
    assert result.citation_validity_rate == 2 / 6
    assert reasons == {
        "chunk_not_found",
        "source_gate_rejected",
        "malformed_marker",
        "duplicate_marker",
    }
    rejected = [
        marker
        for marker in result.invalid_markers
        if marker.reason == "source_gate_rejected"
    ][0]
    assert rejected.details["reason"] == "source_constraint_violation"
    assert result.references[0].page_num == 3
    assert result.references[0].char_start == 10
    assert result.references[0].chunk_id == valid_chunk.chunk_id
