from datetime import UTC, datetime

from open_deep_research.eval import compute_rag_metrics
from open_deep_research.evidence import (
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    RetrievalEventRecord,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def test_rag_metrics_extended_fields_cover_v3_trace_groups(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-rag-metrics-extended"
    timestamp = _now()
    document = DocumentRecord(
        document_id="DOC_EXTENDED",
        canonical_url="https://example.com/extended",
        original_url="https://example.com/extended",
        title="Extended Metrics",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-extended-doc",
        parser_version="test",
        metadata={
            "fetch_trace": {
                "fetch_time_ms": 25,
                "raw_size_bytes": 1000,
                "cache_hit": True,
            },
            "raw_char_count": 100,
            "clean_char_count": 80,
            "parse_quality": {"warning_count": 1},
        },
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_EXTENDED_C0001",
        document_id=document.document_id,
        text="Extended RAG metrics bind citation, chunk, repair, and funnel traces.",
        section_title="Metrics",
        page_num=None,
        token_count=10,
        chunk_hash="hash-extended-chunk",
        created_at=timestamp,
        metadata={
            "chunk_level": "child",
            "section_path": ["Metrics"],
            "page_range": [2, 3],
            "block_types": ["paragraph", "table"],
            "quality": {
                "size_compliance": 1.0,
                "block_integrity": 0.9,
                "duplicate_ratio": 0.1,
                "low_content": False,
            },
        },
    )
    store.write_document(document)
    store.write_chunks([chunk])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_EXTENDED",
            run_id=run_id,
            task_id="T_EXTENDED",
            query="extended rag metrics",
            provider="fulltext_ingestion",
            timestamp=timestamp,
            num_candidates=4,
            num_fetched=3,
            num_documents_written=1,
            num_chunks_written=1,
        )
    )
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="SCORE_EXTENDED",
                run_id=run_id,
                chunk_id=chunk.chunk_id,
                event_id="RET_EXTENDED",
                task_id="T_EXTENDED",
                final_score=0.95,
                final_rank=1,
                selected_stage="writer",
                selected_for_writer=True,
            )
        ]
    )
    claim = ClaimRecord(
        claim_id="CLAIM_EXTENDED",
        run_id=run_id,
        claim_text="Extended RAG metrics are traceable.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=chunk.chunk_id,
        run_id=run_id,
        support_label="supported",
        support_score=0.9,
        rationale="The chunk directly supports the claim.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="citation_marker",
        repair_round=1,
        pre_repair_label="unsupported",
        post_repair_label="supported",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])
    compression_trace = [
        {
            "compression_funnel_trace": {
                "retrieved": {"count": 2, "chunk_ids": [chunk.chunk_id, "DROPPED"]},
                "after_source_gate": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "DROPPED", "reason": "low_content"}],
                },
                "after_l1_score": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "LOW", "reason": "low_score"}],
                },
                "after_mmr": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "REDUNDANT", "reason": "mmr_redundant"}],
                },
                "after_writer_limits": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "BUDGET", "reason": "writer_budget"}],
                },
            }
        }
    ]

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        rag_profile="dag_fulltext_claim_bound_verified",
        final_report=f"Extended RAG metrics are traceable [[cite:{chunk.chunk_id}]].",
        compression_trace=compression_trace,
        task_evidence_metrics={
            "task_count": 2,
            "avg_queries_per_task": 1.5,
            "retrieved_chunks_per_task": 4.0,
            "selected_chunks_per_task": 2.0,
            "cited_chunks_per_task": 1.0,
            "task_evidence_precision": 0.5,
            "coverage_gap_count_before_repair": 3,
            "coverage_gap_count_after_repair": 1,
            "duplicate_task_ratio": 0.25,
        },
    )

    assert metrics.fetch_success_rate == 0.75
    assert metrics.parser_success_rate == 1 / 3
    assert metrics.cache_hit_rate == 1.0
    assert metrics.section_title_coverage == 1.0
    assert metrics.page_num_coverage == 1.0
    assert metrics.table_chunk_count == 1
    assert metrics.cited_chunks_with_page_num_ratio == 1.0
    assert metrics.dropped_by_low_content == 1
    assert metrics.dropped_by_low_score == 1
    assert metrics.dropped_by_mmr_redundancy == 1
    assert metrics.dropped_by_writer_budget == 1
    assert metrics.claims_bound_by_marker == 1
    assert metrics.task_count == 2
    assert metrics.avg_queries_per_task == 1.5
    assert metrics.retrieved_chunks_per_task == 4.0
    assert metrics.selected_chunks_per_task == 2.0
    assert metrics.cited_chunks_per_task == 1.0
    assert metrics.task_evidence_precision == 0.5
    assert metrics.coverage_gap_count_before_repair == 3
    assert metrics.coverage_gap_count_after_repair == 1
    assert metrics.duplicate_task_ratio == 0.25
    assert metrics.unsupported_before_repair == 1
    assert metrics.unsupported_after_repair == 0
    assert metrics.claims_repaired_with_new_evidence == 1
