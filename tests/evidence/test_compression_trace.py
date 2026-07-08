from datetime import UTC, datetime

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    ChunkScoreRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    compress_chunks,
)
from open_deep_research.retrieval import SourceRequirement


def _config(**overrides) -> Configuration:
    payload = {
        "embedding_provider": "mock",
        "embedding_fallback_provider": "mock",
        "max_chunks_for_task_writer": 2,
        "max_chunks_per_document": 1,
        "max_chunks_per_domain": 1,
    }
    payload.update(overrides)
    return Configuration.from_runnable_config({"configurable": payload})


def _document(
    document_id: str,
    *,
    source_family: str = "peer_reviewed_journal",
    domain: str | None = None,
    source_constraint_score: float = 1.0,
) -> DocumentRecord:
    domain = domain or f"{document_id.lower()}.example"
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


def _chunk(chunk_id: str, document_id: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=f"{chunk_id} provides traceable compression funnel evidence.",
        token_count=7,
        chunk_hash=f"hash-{chunk_id}",
        created_at=datetime.now(UTC).isoformat(),
    )


def _score(chunk_id: str, score: float) -> ChunkScoreRecord:
    return ChunkScoreRecord(
        score_id=f"SCORE_{chunk_id}",
        run_id="run-compression-trace",
        task_id="T_COMPRESSION_TRACE",
        chunk_id=chunk_id,
        final_score=score,
        relevance_score=score,
        selected_stage="chunk_retrieval",
    )


@pytest.mark.asyncio
async def test_compression_funnel_trace_reports_stage_counts_and_drop_reasons():
    allowed_doc = _document("DOC_ALLOWED", domain="shared.example")
    same_doc = _document("DOC_ALLOWED", domain="shared.example")
    same_domain_doc = _document("DOC_SAME_DOMAIN", domain="shared.example")
    low_score_doc = _document("DOC_LOW_SCORE", domain="low-score.example")
    disallowed_doc = _document(
        "DOC_PREPRINT",
        source_family="academic_preprint",
        domain="preprint.example",
    )
    weak_source_doc = _document(
        "DOC_WEAK",
        source_constraint_score=0.2,
        domain="weak.example",
    )
    documents = {
        doc.document_id: doc
        for doc in [
            allowed_doc,
            same_doc,
            same_domain_doc,
            low_score_doc,
            disallowed_doc,
            weak_source_doc,
        ]
    }
    chunks = [
        _chunk("CHUNK_ALLOWED", allowed_doc.document_id),
        _chunk("CHUNK_SAME_DOC", same_doc.document_id),
        _chunk("CHUNK_SAME_DOMAIN", same_domain_doc.document_id),
        _chunk("CHUNK_LOW_SCORE", low_score_doc.document_id),
        _chunk("CHUNK_PREPRINT", disallowed_doc.document_id),
        _chunk("CHUNK_WEAK", weak_source_doc.document_id),
    ]
    scores = [
        _score("CHUNK_ALLOWED", 0.95),
        _score("CHUNK_SAME_DOC", 0.94),
        _score("CHUNK_SAME_DOMAIN", 0.93),
        _score("CHUNK_LOW_SCORE", 0.1),
        _score("CHUNK_PREPRINT", 0.9),
        _score("CHUNK_WEAK", 0.89),
    ]

    selected, trace = await compress_chunks(
        configurable=_config(max_chunks_for_task_writer=3),
        run_id="run-compression-trace",
        task_id="T_COMPRESSION_TRACE",
        query="traceable compression funnel evidence",
        chunks=chunks,
        chunk_scores=scores,
        documents_by_id=documents,
        source_requirement=SourceRequirement(require_peer_reviewed=True),
        l1_top_k=3,
        l2_top_k=3,
        l3_top_k=3,
    )

    funnel = trace.compression_funnel_trace

    assert [chunk.chunk_id for chunk in selected] == ["CHUNK_ALLOWED"]
    assert funnel["retrieved"]["count"] == 6
    assert funnel["after_source_gate"]["count"] == 4
    assert funnel["after_l1_score"]["count"] == 3
    assert funnel["after_mmr"]["count"] == 3
    assert funnel["after_writer_limits"]["count"] == 1
    assert {
        drop["reason"] for drop in funnel["after_source_gate"]["dropped"]
    } == {
        "source_constraint_score_too_low",
        "source_family_not_allowed",
    }
    assert {
        drop["reason"] for drop in funnel["after_l1_score"]["dropped"]
    } == {"low_score"}
    assert {
        drop["reason"] for drop in funnel["after_writer_limits"]["dropped"]
    } == {"document_limit", "domain_limit"}
