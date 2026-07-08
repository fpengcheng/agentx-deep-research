import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from open_deep_research.configuration import Configuration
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
from open_deep_research.manifest import build_run_manifest
from open_deep_research.writer import format_references, render_chunk_citations


def now() -> str:
    return datetime.now(UTC).isoformat()


def seed_chunk(store: EvidenceStore, *, run_id: str = "run-metrics") -> EvidenceChunkRecord:
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_METRICS",
        canonical_url="https://example.com/evidence",
        original_url="https://example.com/evidence?utm_source=test",
        title="Evidence Metrics Report",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/plain",
        content_hash="hash-metrics-doc",
        parser_version="test",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_METRICS_C0000_abcdef1234",
        document_id=document.document_id,
        text="Full-text evidence supports claim-level citations and traceable RAG metrics.",
        section_title="Findings",
        page_num=2,
        char_start=10,
        char_end=82,
        token_count=10,
        chunk_hash="hash-metrics-chunk",
        created_at=timestamp,
    )
    store.write_document(document)
    store.write_chunks([chunk])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_METRICS",
            run_id=run_id,
            task_id="T_METRICS",
            query="RAG metrics",
            provider="fulltext_ingestion",
            timestamp=timestamp,
            num_candidates=1,
            num_fetched=1,
            num_documents_written=1,
            num_chunks_written=1,
        )
    )
    return chunk


def test_render_chunk_citations_maps_markers_to_references(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_chunk(store)
    text = (
        f"Claim one is supported [[cite:{chunk.chunk_id}]]. "
        f"Claim two reuses it [[cite:{chunk.chunk_id}]]. "
        "Missing marker [[cite:CHUNK_MISSING]]."
    )

    result = render_chunk_citations(text, store=store)

    assert result.rendered_text.count("[1]") == 2
    assert "[citation missing]" in result.rendered_text
    assert result.marker_count == 3
    assert result.valid_marker_count == 2
    assert result.citation_validity_rate == 2 / 3
    assert len(result.references) == 1
    assert result.references[0].chunk_id == chunk.chunk_id
    assert "Evidence Metrics Report" in format_references(result.references)


def test_render_chunk_citations_resolves_parent_chunks_to_child_anchor(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    child = seed_chunk(store)
    timestamp = now()
    parent = EvidenceChunkRecord(
        chunk_id="DOC_METRICS_P0000_parent",
        document_id=child.document_id,
        text="Parent overview should help writer context but not final citations.",
        section_title="Findings",
        page_num=2,
        char_start=0,
        char_end=66,
        token_count=10,
        chunk_hash="hash-parent-citation",
        created_at=timestamp,
        metadata={
            "chunk_level": "parent",
            "should_cite": False,
            "child_chunk_ids": [child.chunk_id],
        },
    )
    store.write_chunks([parent])

    result = render_chunk_citations(
        f"Parent overview marker [[cite:{parent.chunk_id}]].",
        store=store,
    )

    assert result.marker_count == 1
    assert result.valid_marker_count == 1
    assert result.invalid_marker_count == 0
    assert result.invalid_chunk_ids == []
    assert result.references[0].chunk_id == child.chunk_id
    assert result.cited_chunk_ids == [child.chunk_id]
    assert "[citation missing]" not in result.rendered_text


def test_render_chunk_citations_rejects_parent_without_child_anchor(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    child = seed_chunk(store)
    timestamp = now()
    parent = EvidenceChunkRecord(
        chunk_id="DOC_METRICS_P0001_parent",
        document_id=child.document_id,
        text="Parent overview should help writer context but not final citations.",
        section_title="Findings",
        page_num=2,
        char_start=0,
        char_end=66,
        token_count=10,
        chunk_hash="hash-parent-citation-no-child",
        created_at=timestamp,
        metadata={"chunk_level": "parent", "should_cite": False},
    )
    store.write_chunks([parent])

    result = render_chunk_citations(
        f"Parent overview marker [[cite:{parent.chunk_id}]].",
        store=store,
    )

    assert result.marker_count == 1
    assert result.valid_marker_count == 0
    assert result.invalid_marker_count == 1
    assert result.invalid_markers[0].reason == "non_citable_chunk"
    assert result.invalid_chunk_ids == [parent.chunk_id]
    assert result.references == []
    assert result.cited_chunk_ids == []
    assert "[citation missing]" in result.rendered_text


def test_compute_rag_metrics_uses_fulltext_claim_and_citation_state(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-metrics"
    chunk = seed_chunk(store, run_id=run_id)
    timestamp = now()
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_CLAIM_REPAIR",
            run_id=run_id,
            task_id="red_blue_active_search:CLAIM_METRICS",
            query="Full-text evidence supports traceable RAG metrics",
            provider="active_search_fulltext_ingestion",
            timestamp=timestamp,
            num_candidates=1,
            num_fetched=1,
            num_documents_written=1,
            num_chunks_written=1,
            metadata={
                "claim_id": "CLAIM_METRICS",
                "active_search_run_id": run_id,
            },
        )
    )
    store.add_evidence(
        task_id="T_METRICS",
        query="RAG metrics",
        source_url="https://example.com/evidence",
        title="Evidence Metrics Report",
        chunk_text=chunk.text,
        summary=chunk.text,
        search_provider="unit",
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="full text chunk",
        is_external_source=True,
        selected_stage="raw_fulltext",
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path="mock:mock",
        score=0.9,
        metadata={"fulltext_ingestion": True, "chunk_id": chunk.chunk_id},
    )
    store.add_evidence(
        task_id="T_METRICS",
        query="RAG metrics",
        source_url="https://example.com/snippet",
        title="Snippet",
        chunk_text="Search snippet evidence.",
        summary="Search snippet evidence.",
        search_provider="unit",
        retrieval_status="success",
        evidence_quality="medium",
        evidence_quality_reason="snippet",
        is_external_source=True,
        selected_stage="raw",
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path="mock:mock",
        score=0.5,
    )
    claim = ClaimRecord(
        claim_id="CLAIM_METRICS",
        run_id=run_id,
        claim_text="Full-text evidence supports traceable RAG metrics.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=chunk.chunk_id,
        run_id=run_id,
        support_label="supported",
        support_score=0.95,
        rationale="Chunk directly supports the claim.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="citation_marker",
        repair_round=1,
        pre_repair_label="unsupported",
        post_repair_label="supported",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="CS_METRICS",
                run_id=run_id,
                chunk_id=chunk.chunk_id,
                event_id="RET_METRICS",
                task_id="T_METRICS",
                final_score=0.9,
                final_rank=1,
                selected_stage="writer",
                selected_for_writer=True,
            )
        ]
    )

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        rag_profile="dag_fulltext_claim_bound_verified",
        final_report=(
            f"Full-text evidence supports traceable RAG metrics [[cite:{chunk.chunk_id}]]. "
            "This missing citation should lower validity [[cite:CHUNK_MISSING]]."
        ),
    )

    assert metrics.total_evidence_count == 2
    assert metrics.rag_profile == "dag_fulltext_claim_bound_verified"
    assert metrics.full_text_evidence_count == 1
    assert metrics.full_text_evidence_ratio == 0.5
    assert metrics.snippet_only_evidence_ratio == 0.5
    assert metrics.num_documents == 1
    assert metrics.num_chunks == 1
    assert metrics.writer_selected_chunk_count == 1
    assert metrics.unique_document_count_in_writer == 1
    assert metrics.unique_domain_count_in_writer == 1
    assert metrics.claim_count == 1
    assert metrics.claims_requiring_citation == 1
    assert metrics.claims_bound_by_marker == 1
    assert metrics.claims_bound_by_retriever == 0
    assert metrics.claims_bound_by_legacy == 0
    assert metrics.claims_without_binding == 0
    assert metrics.binding_method_counts == {"citation_marker": 1}
    assert metrics.supported_claim_count == 1
    assert metrics.claim_support_rate == 1.0
    assert metrics.citation_marker_count == 2
    assert metrics.valid_citation_marker_count == 1
    assert metrics.invalid_citation_marker_count == 1
    assert metrics.citation_validity_rate == 0.5
    assert metrics.cited_domain_count == 1
    assert metrics.retrieval_event_count == 2
    assert metrics.source_compliance_rate == 1.0
    assert metrics.unsupported_before_repair == 1
    assert metrics.unsupported_after_repair == 0
    assert metrics.weakly_supported_before_repair == 0
    assert metrics.weakly_supported_after_repair == 0
    assert metrics.claims_deleted == 0
    assert metrics.claims_downgraded == 0
    assert metrics.claims_repaired_with_new_evidence == 1
    assert metrics.gap_repair_attempt_count == 1
    assert metrics.gap_repair_success_count == 1
    assert metrics.gap_repair_success_rate == 1.0
    assert metrics.average_chunks_per_claim == 1.0


def test_compute_rag_metrics_exports_weak_support_repair_counts(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-weak-repair"
    chunk = seed_chunk(store, run_id=run_id)
    timestamp = now()
    claim = ClaimRecord(
        claim_id="CLAIM_WEAK",
        run_id=run_id,
        claim_text="The evidence only weakly supports this claim.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=chunk.chunk_id,
        run_id=run_id,
        support_label="partially_supported",
        support_score=0.55,
        rationale="The chunk provides partial context but not decisive support.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="citation_marker",
        repair_round=1,
        pre_repair_label="partially_supported",
        post_repair_label="partially_supported",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        final_report=f"Weak claim [[cite:{chunk.chunk_id}]].",
    )

    assert metrics.weakly_supported_before_repair == 1
    assert metrics.weakly_supported_after_repair == 1
    assert metrics.unsupported_before_repair == 0
    assert metrics.unsupported_after_repair == 0


def test_compute_rag_metrics_source_compliance_uses_source_gate(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-source-compliance"
    good_chunk = seed_chunk(store, run_id=run_id)
    timestamp = now()
    bad_document = DocumentRecord(
        document_id="DOC_BAD_SOURCE",
        canonical_url="https://example.com/bad",
        original_url="https://example.com/bad",
        title="Non-compliant Source",
        domain="example.com",
        source_family="web",
        fetched_at=timestamp,
        content_type="text/plain",
        content_hash="hash-bad-source-doc",
        parser_version="test",
        metadata={"source_constraint_violation": True},
    )
    bad_chunk = EvidenceChunkRecord(
        chunk_id="DOC_BAD_SOURCE_C0000_bad",
        document_id=bad_document.document_id,
        text="This chunk exists but violates the source constraint.",
        char_start=0,
        char_end=54,
        token_count=8,
        chunk_hash="hash-bad-source-chunk",
        created_at=timestamp,
    )
    store.write_document(bad_document)
    store.write_chunks([bad_chunk])

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        final_report=(
            f"Good citation [[cite:{good_chunk.chunk_id}]]. "
            f"Bad citation [[cite:{bad_chunk.chunk_id}]]. "
            "Missing citation [[cite:CHUNK_MISSING]]."
        ),
    )

    assert metrics.citation_marker_count == 3
    assert metrics.valid_citation_marker_count == 1
    assert metrics.citation_validity_rate == 1 / 3
    assert metrics.source_compliance_rate == 0.5
    assert metrics.raw_candidate_count == 2
    assert metrics.eligible_candidate_count == 1
    assert metrics.rejected_by_source_constraint == 1
    assert metrics.rejected_by_low_content == 0
    assert metrics.rejected_by_source_family == 0
    assert metrics.rejected_by_missing_metadata == 0
    assert metrics.source_gate_recall_loss_estimate == 0.5


def test_compute_rag_metrics_exports_ingestion_chunk_funnel_and_cost_fields(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-extended-metrics"
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_EXTENDED",
        canonical_url="https://example.com/extended",
        original_url="https://example.com/extended",
        title="Extended Metrics Source",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-extended-doc",
        parser_version="test",
        metadata={
            "parse_quality": {"warning_count": 2},
            "low_content": False,
            "raw_char_count": 200,
            "clean_char_count": 100,
            "fetch_trace": {
                "fetch_time_ms": 120,
                "raw_size_bytes": 2048,
                "max_size_bytes": 1024,
                "cache_hit": True,
            },
        },
    )
    parent = EvidenceChunkRecord(
        chunk_id="DOC_EXTENDED_P0000_parent",
        document_id=document.document_id,
        text="Parent section overview for extended RAG metrics.",
        section_title="Overview",
        page_num=1,
        char_start=0,
        char_end=44,
        token_count=7,
        chunk_hash="hash-parent",
        created_at=timestamp,
        metadata={
            "chunk_level": "parent",
            "quality": {"size_compliance": 0.9, "block_integrity": 1.0, "duplicate_ratio": 0.1},
        },
    )
    child = EvidenceChunkRecord(
        chunk_id="DOC_EXTENDED_C0000_child",
        document_id=document.document_id,
        text="Child claim evidence contains a table-aware metric.",
        section_title="Overview",
        page_num=1,
        char_start=0,
        char_end=48,
        token_count=8,
        chunk_hash="hash-child",
        created_at=timestamp,
        metadata={
            "chunk_level": "child",
            "table_count": 1,
            "quality": {"size_compliance": 1.0, "block_integrity": 1.0, "duplicate_ratio": 0.0},
        },
    )
    store.write_document(document)
    store.write_chunks([parent, child])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_EXTENDED",
            run_id=run_id,
            task_id="T_EXTENDED",
            query="extended RAG metrics",
            provider="unit",
            timestamp=timestamp,
            num_candidates=4,
            num_fetched=3,
            num_documents_written=1,
            num_chunks_written=2,
            metadata={"latency_seconds": 1.5},
        )
    )
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="S_PARENT",
                run_id=run_id,
                chunk_id=parent.chunk_id,
                task_id="T_EXTENDED",
                final_score=0.5,
                selected_stage="retrieved",
            ),
            ChunkScoreRecord(
                score_id="S_CHILD",
                run_id=run_id,
                chunk_id=child.chunk_id,
                task_id="T_EXTENDED",
                final_score=0.9,
                final_rank=1,
                selected_stage="L2_mmr_compressed",
                selected_for_writer=True,
            ),
        ]
    )
    claim = ClaimRecord(
        claim_id="CLAIM_EXTENDED",
        run_id=run_id,
        claim_text="Child claim evidence contains a table-aware metric.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=child.chunk_id,
        run_id=run_id,
        support_label="supported",
        support_score=0.9,
        rationale="Direct support.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="chunk_retriever",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        final_report=f"Metric claim [[cite:{child.chunk_id}]].",
    )

    assert metrics.fetch_success_rate == 0.75
    assert metrics.fetch_failure_rate == 0.25
    assert metrics.parser_success_rate == 1 / 3
    assert metrics.avg_fetch_time_ms == 120.0
    assert metrics.p95_fetch_time_ms == 120.0
    assert metrics.cache_hit_rate == 1.0
    assert metrics.content_type_distribution == {"text/html": 1}
    assert metrics.oversized_document_count == 1
    assert metrics.clean_raw_ratio_avg == 0.5
    assert metrics.parser_warning_count == 2
    assert metrics.parent_chunk_count == 1
    assert metrics.child_chunk_count == 1
    assert metrics.table_chunk_count == 1
    assert metrics.block_integrity_avg == 1.0
    assert metrics.size_compliance_avg == 0.95
    assert metrics.retrieved_chunk_count == 2
    assert metrics.eligible_chunk_count == 2
    assert metrics.compressed_chunk_count == 1
    assert metrics.cited_chunk_count == 1
    assert metrics.claim_bound_chunk_count == 1
    assert metrics.cited_document_count == 1
    assert metrics.cited_chunks_with_page_num_ratio == 1.0
    assert metrics.search_call_count == 1
    assert metrics.fetched_document_count == 1
    assert metrics.total_runtime_seconds == 1.5


def test_compute_rag_metrics_counts_adaptive_chunk_metadata_context(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-adaptive-context"
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_ADAPTIVE_CONTEXT",
        canonical_url="https://example.com/adaptive-context",
        original_url="https://example.com/adaptive-context",
        title="Adaptive Context Source",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-adaptive-context-doc",
        parser_version="test",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_ADAPTIVE_CONTEXT_C0000_child",
        document_id=document.document_id,
        text="Adaptive chunk metadata carries section, page range, and table context.",
        section_title=None,
        page_num=None,
        char_start=0,
        char_end=74,
        token_count=10,
        chunk_hash="hash-adaptive-context-chunk",
        created_at=timestamp,
        metadata={
            "chunk_level": "child",
            "section_path": ["Results", "Table 1"],
            "page_range": [3, 4],
            "block_types": ["table"],
            "quality": {
                "size_compliance": 1.0,
                "block_integrity": 1.0,
                "duplicate_ratio": 0.0,
            },
        },
    )
    store.write_document(document)
    store.write_chunks([chunk])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_ADAPTIVE_CONTEXT",
            run_id=run_id,
            task_id="T_ADAPTIVE_CONTEXT",
            query="adaptive context",
            provider="unit",
            timestamp=timestamp,
            num_candidates=1,
            num_fetched=1,
            num_documents_written=1,
            num_chunks_written=1,
        )
    )

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        final_report=f"Adaptive citation [[cite:{chunk.chunk_id}]].",
    )

    assert metrics.section_title_coverage == 1.0
    assert metrics.page_num_coverage == 1.0
    assert metrics.table_chunk_count == 1
    assert metrics.cited_chunks_with_page_num_ratio == 1.0


def test_compute_rag_metrics_counts_compression_funnel_drop_reasons(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    run_id = "run-compression-drops"
    chunk = seed_chunk(store, run_id=run_id)
    compression_trace = [
        {
            "trace_type": "chunk_compression_funnel",
            "task_id": "T_DROPS",
            "compression_funnel_trace": {
                "retrieved": {"count": 6, "chunk_ids": [chunk.chunk_id]},
                "after_source_gate": {
                    "count": 4,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [
                        {"chunk_id": "LOW", "reason": "low_content"},
                        {
                            "chunk_id": "CONSTRAINT",
                            "reason": "source_constraint_score_too_low",
                        },
                        {
                            "chunk_id": "FAMILY",
                            "reason": "source_family_not_allowed",
                        },
                    ],
                },
                "after_l1_score": {
                    "count": 3,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "LOW_SCORE", "reason": "low_score"}],
                },
                "after_mmr": {
                    "count": 2,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [{"chunk_id": "MMR", "reason": "mmr_redundant"}],
                },
                "after_writer_limits": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [
                        {"chunk_id": "DOC", "reason": "document_limit"},
                        {"chunk_id": "DOMAIN", "reason": "domain_limit"},
                        {"chunk_id": "BUDGET", "reason": "writer_budget"},
                    ],
                },
            },
        }
    ]

    metrics = compute_rag_metrics(
        store=store,
        run_id=run_id,
        final_report=f"Compression drop claim [[cite:{chunk.chunk_id}]].",
        compression_trace=compression_trace,
    )

    assert metrics.dropped_by_low_content == 1
    assert metrics.dropped_by_source_constraint == 1
    assert metrics.dropped_by_source_family == 1
    assert metrics.dropped_by_low_score == 1
    assert metrics.dropped_by_mmr_redundancy == 1
    assert metrics.dropped_by_document_limit == 1
    assert metrics.dropped_by_domain_limit == 1
    assert metrics.dropped_by_writer_budget == 1


def test_eval_rag_trace_script_writes_metrics_and_trace(tmp_path):
    db_path = tmp_path / "evidence.db"
    store = EvidenceStore(str(db_path))
    chunk = seed_chunk(store, run_id="run-script")
    timestamp = now()
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="SCORE_SCRIPT",
                run_id="run-script",
                chunk_id=chunk.chunk_id,
                event_id="RET_METRICS",
                task_id="T_SCRIPT",
                final_score=0.9,
                final_rank=1,
                selected_stage="writer",
                selected_for_writer=True,
            )
        ]
    )
    claim = ClaimRecord(
        claim_id="CLAIM_SCRIPT",
        run_id="run-script",
        claim_text="Script report claim.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=chunk.chunk_id,
        run_id="run-script",
        support_label="supported",
        support_score=0.95,
        rationale="The chunk supports the script claim.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="citation_marker",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])
    report_path = tmp_path / "report.md"
    report_path.write_text(
        f"Script report claim [[cite:{chunk.chunk_id}]].",
        encoding="utf-8",
    )
    for name in [
        "ingestion_trace.json",
        "chunk_quality_trace.json",
        "compression_trace.json",
        "claim_evidence_outline.json",
        "citation_render_trace.json",
        "claims.json",
        "claim_evidence_bindings.json",
        "red_blue_audit.json",
        "active_search_trace.json",
        "iterative_retrieval_trace.json",
        "run_manifest.json",
    ]:
        (tmp_path / name).write_text("{}", encoding="utf-8")
    metrics_path = tmp_path / "rag_metrics.json"
    trace_path = tmp_path / "rag_trace.json"
    verified_trace_path = tmp_path / "verified_trace_check.json"
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/eval_rag_trace.py",
            "--db",
            str(db_path),
            "--run-id",
            "run-script",
            "--final-report",
            str(report_path),
            "--rag-profile",
            "dag_fulltext",
            "--output",
            str(metrics_path),
            "--trace-output",
            str(trace_path),
            "--trace-dir",
            str(tmp_path),
            "--verified-trace-output",
            str(verified_trace_path),
            "--strict-verified-trace",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    stdout_payload = json.loads(completed.stdout)
    metrics_payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    trace_payload = json.loads(trace_path.read_text(encoding="utf-8"))
    verified_trace_payload = json.loads(
        verified_trace_path.read_text(encoding="utf-8")
    )
    assert stdout_payload["rag_profile"] == "dag_fulltext"
    assert metrics_payload["citation_validity_rate"] == 1.0
    assert trace_payload["counts"]["retrieval_events"] == 1
    assert verified_trace_payload["is_valid_verified_trace"] is True
    assert verified_trace_payload["missing"] == []


def test_inspect_evidence_store_script_prints_document_chunk_counts(tmp_path):
    db_path = tmp_path / "evidence.db"
    store = EvidenceStore(str(db_path))
    seed_chunk(store, run_id="run-inspect")
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/inspect_evidence_store.py",
            "--db",
            str(db_path),
            "--run-id",
            "run-inspect",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(completed.stdout)
    assert payload["run_id"] == "run-inspect"
    assert payload["counts"]["documents"] == 1
    assert payload["counts"]["chunks"] == 1
    assert payload["counts"]["retrieval_events"] == 1


def test_run_manifest_tracks_rag_metrics_artifact_and_config(tmp_path):
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()
    (trace_dir / "rag_metrics.json").write_text("{}", encoding="utf-8")
    (trace_dir / "claim_evidence_outline.json").write_text("{}", encoding="utf-8")
    (trace_dir / "citation_render_trace.json").write_text("{}", encoding="utf-8")
    config = Configuration.from_runnable_config(
        {"configurable": {"rag_profile": "dag_fulltext"}}
    )

    manifest = build_run_manifest(
        run_id="run-manifest",
        trace_dir=trace_dir,
        configurable=config,
    )

    artifacts = {artifact["name"]: artifact for artifact in manifest["artifacts"]}
    assert artifacts["rag_metrics.json"]["status"] == "present"
    assert artifacts["claim_evidence_outline.json"]["status"] == "present"
    assert artifacts["citation_render_trace.json"]["status"] == "present"
    assert manifest["config_snapshot"]["rag_profile"] == "dag_fulltext"
    assert manifest["config_snapshot"]["enable_fulltext_ingestion"] is True
