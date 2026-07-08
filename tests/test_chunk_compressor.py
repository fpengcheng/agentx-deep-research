from datetime import UTC, datetime

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    ChunkScoreRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    compress_chunks,
)
from open_deep_research.retrieval import SourceRequirement


def _config(**overrides) -> Configuration:
    payload = {
        "embedding_provider": "mock",
        "embedding_fallback_provider": "mock",
        "max_chunks_for_task_writer": 3,
        "max_chunks_per_document": 1,
        "max_chunks_per_domain": 1,
        "min_independent_documents_for_high_risk": 2,
    }
    payload.update(overrides)
    return Configuration.from_runnable_config({"configurable": payload})


def _document(
    document_id: str,
    *,
    source_family: str = "peer_reviewed_journal",
    domain: str = "journal.example",
    source_constraint_score: float = 1.0,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://{domain}/{document_id}",
        original_url=f"https://{domain}/{document_id}",
        title=document_id,
        domain=domain,
        source_family=source_family,
        fetched_at=datetime.now(UTC).isoformat(),
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        source_constraint_score=source_constraint_score,
    )


def _chunk(chunk_id: str, document_id: str, text: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        token_count=len(text.split()),
        chunk_hash=f"hash-{chunk_id}",
        created_at=datetime.now(UTC).isoformat(),
    )


def _score(chunk_id: str, score: float) -> ChunkScoreRecord:
    return ChunkScoreRecord(
        score_id=f"CS_{chunk_id}",
        run_id="run-compress",
        task_id="T_COMPRESS",
        chunk_id=chunk_id,
        relevance_score=score,
        final_score=score,
        selected_stage="chunk_retrieval",
    )


@pytest.mark.asyncio
async def test_compress_chunks_filters_source_requirement_and_marks_writer_selection(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    journal = _document("DOC_JOURNAL", source_family="peer_reviewed_journal")
    preprint = _document("DOC_PREPRINT", source_family="academic_preprint")
    low_score = _document(
        "DOC_LOW",
        source_family="peer_reviewed_journal",
        domain="low.example",
        source_constraint_score=0.2,
    )
    documents = {doc.document_id: doc for doc in [journal, preprint, low_score]}
    chunks = [
        _chunk("CHUNK_JOURNAL", journal.document_id, "Traceable claim support from a journal."),
        _chunk("CHUNK_PREPRINT", preprint.document_id, "Traceable claim support from a preprint."),
        _chunk("CHUNK_LOW", low_score.document_id, "Traceable claim support from a low score source."),
    ]
    for document in documents.values():
        store.write_document(document)
    store.write_chunks(chunks)
    scores = [_score(chunk.chunk_id, 0.9 - index * 0.1) for index, chunk in enumerate(chunks)]
    store.write_chunk_scores(scores)

    selected, trace = await compress_chunks(
        configurable=_config(),
        run_id="run-compress",
        task_id="T_COMPRESS",
        query="traceable claim support",
        chunks=chunks,
        chunk_scores=scores,
        documents_by_id=documents,
        source_requirement=SourceRequirement(require_peer_reviewed=True),
        store=store,
    )

    assert [chunk.chunk_id for chunk in selected] == ["CHUNK_JOURNAL"]
    assert set(trace.source_filtered_chunk_ids) == {"CHUNK_PREPRINT", "CHUNK_LOW"}
    assert trace.selected_chunk_ids == ["CHUNK_JOURNAL"]
    assert trace.compression_funnel_trace["retrieved"]["count"] == 3
    assert trace.compression_funnel_trace["after_source_gate"]["count"] == 1
    assert {
        item["reason"]
        for item in trace.compression_funnel_trace["after_source_gate"]["dropped"]
    } == {"source_family_not_allowed", "source_constraint_score_too_low"}
    assert trace.selection_updates[0]["selected_for_writer"] is True
    writer_chunks = store.list_writer_selected_chunks_for_run("run-compress")
    assert [pair["chunk"].chunk_id for pair in writer_chunks] == ["CHUNK_JOURNAL"]


@pytest.mark.asyncio
async def test_compress_chunks_enforces_document_and_domain_limits():
    doc_a = _document("DOC_A", domain="shared.example")
    doc_b = _document("DOC_B", domain="shared.example")
    doc_c = _document("DOC_C", domain="other.example")
    documents = {doc.document_id: doc for doc in [doc_a, doc_b, doc_c]}
    chunks = [
        _chunk("CHUNK_A1", doc_a.document_id, "Best support for traceable metrics."),
        _chunk("CHUNK_A2", doc_a.document_id, "Second support from same document."),
        _chunk("CHUNK_B1", doc_b.document_id, "Support from same domain."),
        _chunk("CHUNK_C1", doc_c.document_id, "Independent support from another domain."),
    ]
    scores = [
        _score("CHUNK_A1", 0.95),
        _score("CHUNK_A2", 0.94),
        _score("CHUNK_B1", 0.93),
        _score("CHUNK_C1", 0.92),
    ]

    selected, trace = await compress_chunks(
        configurable=_config(max_chunks_for_task_writer=3),
        run_id="run-compress",
        task_id="T_COMPRESS",
        query="traceable metrics support",
        chunks=chunks,
        chunk_scores=scores,
        documents_by_id=documents,
        source_requirement=SourceRequirement(require_peer_reviewed=True),
        l2_top_k=4,
    )

    selected_ids = [chunk.chunk_id for chunk in selected]
    assert "CHUNK_A2" not in selected_ids
    assert "CHUNK_B1" not in selected_ids
    assert set(selected_ids) == {"CHUNK_A1", "CHUNK_C1"}
    assert "CHUNK_A2" in trace.document_limited_chunk_ids
    assert "CHUNK_B1" in trace.domain_limited_chunk_ids
    assert trace.compression_funnel_trace["after_writer_limits"]["count"] == 2
    assert {
        item["reason"]
        for item in trace.compression_funnel_trace["after_writer_limits"]["dropped"]
    } == {"document_limit", "domain_limit"}
    assert trace.independent_document_count == 2
