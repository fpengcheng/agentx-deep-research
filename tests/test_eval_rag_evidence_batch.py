import json
import sys
import tempfile
from datetime import UTC, datetime
from importlib import util
from pathlib import Path

from open_deep_research.evidence import (
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    RetrievalEventRecord,
)


def now() -> str:
    return datetime.now(UTC).isoformat()


def verified_config_snapshot() -> dict:
    return {
        "rag_profile": "dag_fulltext_claim_bound_verified",
        "enable_fulltext_ingestion": True,
        "enable_chunk_level_evidence": True,
        "enable_structured_document_blocks": True,
        "enable_html_parser_ensemble": True,
        "enable_pdf_parser_router": True,
        "enable_ingestion_quality_trace": True,
        "enable_adaptive_evidence_chunker": True,
        "enable_parent_child_chunks": True,
        "enable_sentence_window_metadata": True,
        "enable_table_aware_chunking": True,
        "retrieval_ranking_profile": "auto",
        "enable_retrieval_ablation_trace": True,
        "disable_embedding_when_mock": True,
        "enable_compression_funnel_trace": True,
        "enable_source_gate_explain": True,
        "enable_coverage_aware_compression": True,
        "enable_claim_evidence_outline": True,
        "enable_claim_bound_writer": True,
        "enable_claim_outline_trace": True,
        "enable_citation_render_trace": True,
        "enable_claim_level_verifier": True,
        "enable_claim_level_gap_repair": True,
        "enable_verifier_before_after_metrics": True,
        "red_blue_enabled": True,
        "red_blue_mode": "full",
        "red_blue_enable_active_search": True,
        "red_blue_enable_iterative_retrieval": True,
        "red_blue_active_search_write_back": True,
    }


def verified_active_search_trace_payload() -> dict:
    return {
        "enabled": True,
        "total_candidate_claims": 0,
        "searched_claims": 0,
        "records": [],
        "budget": {"stop_reason": "covered_by_iterative_retrieval"},
    }


def verified_iterative_retrieval_trace_payload(chunk_id: str) -> dict:
    return {
        "enabled": True,
        "total_rounds": 1,
        "total_searched_claims": 1,
        "stop_reason": "confidence_threshold_met",
        "rounds": [
            {
                "round_index": 1,
                "query_count": 1,
                "claim_records": [
                    {
                        "claim_id": "CLAIM_BATCH",
                        "query": "verified batch trace claim",
                        "search_provider_chain": ["local_mock"],
                        "retrieval_status": "success",
                        "new_evidence_ids": [chunk_id],
                        "repair_reason": "unsupported_high",
                        "source_stage": "claim_level_gap_repair",
                        "verdict_before_search": "unsupported",
                        "verdict_after_search": "supported",
                        "action_before_search": "revise",
                        "action_after_search": "keep",
                    }
                ],
                "latency_seconds": 0.01,
                "stop_reason": "confidence_threshold_met",
            }
        ],
    }


def verified_query_constraint_trace_payload() -> dict:
    return {
        "query": "verified batch trace",
        "constraints": {
            "source_constraint": "none",
            "requires_official_source": True,
            "allowed_source_families": ["official_doc", "company_doc"],
            "blocked_source_families": ["low_quality_web", "content_farm"],
        },
        "selected_providers": ["local_mock", "fulltext_ingestion"],
        "blocked_providers": [],
        "source_policy": "official",
        "source_family_requested": ["official_doc"],
        "source_family_allowed": ["official_doc", "company_doc"],
        "actual_source_families": ["official_doc"],
        "provider_routing": {
            "fulltext_provider": "fulltext_ingestion",
            "search_result_providers": ["local_mock", "fulltext_ingestion"],
            "attempted_providers": ["local_mock"],
            "provider_attempts": [
                {
                    "provider": "local_mock",
                    "status": "success",
                    "attempts": [{"attempt": 1, "status": "success", "result_count": 1}],
                }
            ],
            "fallback_used": False,
        },
    }


def load_batch_module():
    repo_root = Path(__file__).parents[1]
    scripts_dir = repo_root / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    spec = util.spec_from_file_location(
        "eval_rag_evidence_batch_under_test",
        scripts_dir / "eval_rag_evidence_batch.py",
    )
    assert spec and spec.loader
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def seed_verified_trace(trace_dir: Path, run_id: str) -> EvidenceChunkRecord:
    trace_dir.mkdir(parents=True)
    store = EvidenceStore(str(trace_dir / "evidence.db"))
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_BATCH",
        canonical_url="https://example.com/batch",
        original_url="https://example.com/batch",
        title="Batch Verified Trace",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-batch-doc",
        parser_version="test",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_BATCH_C0001",
        document_id=document.document_id,
        text="Batch evaluation preserves verified chunk-level RAG traces.",
        section_title="Trace",
        page_num=1,
        char_start=0,
        char_end=58,
        token_count=8,
        chunk_hash="hash-batch-chunk",
        created_at=timestamp,
    )
    store.write_document(document)
    store.write_chunks([chunk])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_BATCH",
            run_id=run_id,
            task_id="T_BATCH",
            query="verified batch trace",
            provider="fulltext_ingestion",
            timestamp=timestamp,
            num_candidates=1,
            num_fetched=1,
            num_documents_written=1,
            num_chunks_written=1,
            source_family_requested=["official_doc"],
            source_family_allowed=["official_doc", "company_doc"],
            metadata={"query_constraint_trace": verified_query_constraint_trace_payload()},
        )
    )
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="SCORE_BATCH",
                run_id=run_id,
                chunk_id=chunk.chunk_id,
                event_id="RET_BATCH",
                task_id="T_BATCH",
                final_score=0.9,
                final_rank=1,
                selected_stage="compressed_l1",
                selected_for_writer=True,
            )
        ]
    )
    claim = ClaimRecord(
        claim_id="CLAIM_BATCH",
        run_id=run_id,
        claim_text="Batch evaluation preserves verified chunk-level RAG traces.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id=claim.claim_id,
        chunk_id=chunk.chunk_id,
        run_id=run_id,
        support_label="supported",
        support_score=0.95,
        rationale="The chunk directly supports the claim.",
        verifier_model="unit",
        verified_at=timestamp,
        binding_method="citation_marker",
        repair_round=1,
        pre_repair_label="unsupported",
        post_repair_label="supported",
        metadata={
            "citation_alignment_status": "aligned_to_marker",
            "source_compliance_status": "compliant",
            "source_compliance_reasons": [],
        },
    )
    store.write_claims([claim])
    store.write_claim_supports([support])
    return chunk


def write_verified_artifacts(
    trace_dir: Path,
    chunk: EvidenceChunkRecord,
    *,
    run_id: str,
) -> None:
    trace_dir.joinpath("final_report.md").write_text(
        f"Batch evaluation preserves traceability [[cite:{chunk.chunk_id}]].",
        encoding="utf-8",
    )
    payloads = {
        "ingestion_trace.json": [
            {
                "url": "https://example.com/batch",
                "canonical_url": "https://example.com/batch",
                "provider": "unit",
                "source_family_hint": "official_doc",
                "document_id": chunk.document_id,
                "content_type": "text/html",
                "parser_version": "test",
                "document_title": "Batch Verified Trace",
                "document_domain": "example.com",
                "document_source_family": "official_doc",
                "used_cached_document": False,
                "fetch_trace": {
                    "url": "https://example.com/batch",
                    "content_type": "text/html",
                    "fetch_time_ms": 0.0,
                    "raw_size_bytes": 128,
                    "cache_hit": False,
                },
                "fetch_time_ms": 0.0,
                "raw_size_bytes": 128,
                "cache_hit": False,
                "status": "success",
                "error": None,
                "chunk_count": 1,
                "chunk_ids": [chunk.chunk_id],
                "parse_quality": {"quality": "high"},
            }
        ],
        "chunk_quality_trace.json": [
            {
                "document_id": chunk.document_id,
                "chunk_id": chunk.chunk_id,
                "chunk_level": "child",
                "retrieval_role": "evidence",
                "token_count": chunk.token_count,
                "section_title": chunk.section_title,
                "section_path": ["Trace"],
                "page_num": chunk.page_num,
                "page_range": [chunk.page_num],
                "table_count": 0,
                "parent_chunk_id": None,
                "child_chunk_ids": [],
                "used_cached_document": False,
                "quality": {
                    "size_compliance": 1.0,
                    "block_integrity": 1.0,
                    "section_coherence": 1.0,
                    "overlap_ratio": 0.0,
                    "duplicate_ratio": 0.0,
                    "table_integrity": None,
                    "citation_density": 0.0,
                    "numeric_density": 0.0,
                    "low_content": False,
                },
                "low_content": False,
            }
        ],
        "compression_trace.json": [
            {
                "trace_type": "chunk_compression_funnel",
                "task_id": "T_BATCH",
                "selected_chunk_ids": [chunk.chunk_id],
                "compression_funnel_trace": {
                    "retrieved": {"count": 1, "chunk_ids": [chunk.chunk_id]},
                    "after_source_gate": {
                        "count": 1,
                        "chunk_ids": [chunk.chunk_id],
                        "dropped": [],
                    },
                    "after_l1_score": {
                        "count": 1,
                        "chunk_ids": [chunk.chunk_id],
                        "dropped": [{"chunk_id": "DROPPED_LOW", "reason": "low_score"}],
                    },
                    "after_mmr": {
                        "count": 1,
                        "chunk_ids": [chunk.chunk_id],
                        "dropped": [],
                    },
                    "after_writer_limits": {
                        "count": 1,
                        "chunk_ids": [chunk.chunk_id],
                        "dropped": [
                            {"chunk_id": "DROPPED_BUDGET", "reason": "writer_budget"}
                        ],
                    },
                },
            }
        ],
        "claim_evidence_outline.json": {
            "outline_id": f"claim_outline:{run_id}",
            "run_id": run_id,
            "items": [
                {
                    "claim_id": "CO_BATCH",
                    "claim_text": "Batch evaluation preserves verified chunk-level RAG traces.",
                    "action": "keep",
                    "chunk_ids": [chunk.chunk_id],
                    "evidence_ids": [],
                    "risk_level": "medium",
                    "required_evidence_count": 1,
                    "coverage_ids": ["COV_BATCH"],
                    "section_hint": "Trace",
                    "confidence": "high",
                    "rationale": "Bound to chunk-level evidence.",
                    "citation_markers": [f"[[cite:{chunk.chunk_id}]]"],
                }
            ],
            "summary": {
                "keep_claim_count": 1,
                "drop_claim_count": 0,
                "repair_claim_count": 0,
                "claims_without_evidence": 0,
                "avg_chunks_per_keep_claim": 1.0,
                "coverage_ids_covered": ["COV_BATCH"],
                "coverage_ids_missing": [],
            },
        },
        "coverage_evidence_pack.json": [
            {
                "coverage_id": "COV_BATCH",
                "coverage_description": "Verify batch traceability.",
                "coverage_status": "covered",
                "coverage_depth_score": 0.9,
                "top_evidence": [
                    {
                        "evidence_id": "E_BATCH",
                        "title": "Batch Verified Trace",
                        "source_url": "https://example.com/batch",
                        "source_family": "official_doc",
                        "evidence_quality": "high",
                        "excerpt": chunk.text,
                        "why_relevant": "Selected writer evidence linked to COV_BATCH.",
                        "supports": "Verify batch traceability.",
                        "chunk_id": chunk.chunk_id,
                        "parent_chunk_id": None,
                        "parent_context": chunk.text,
                        "citation_anchor": {
                            "chunk_id": chunk.chunk_id,
                            "document_id": chunk.document_id,
                            "url": "https://example.com/batch",
                            "title": "Batch Verified Trace",
                            "section": "Trace",
                            "page": 1,
                        },
                        "citation_safe": True,
                        "source_quality_tier": "high",
                        "support_status": "supported",
                        "supported_claims": [
                            "Batch evaluation preserves verified chunk-level RAG traces."
                        ],
                    }
                ],
                "source_diversity": {"official_doc": 1},
                "evidence_coverage": {
                    "evidence_count": 1,
                    "strong_evidence_count": 1,
                    "traceable_evidence_count": 1,
                    "citation_safe_count": 1,
                    "unique_source_count": 1,
                    "support_status_counts": {"supported": 1},
                    "supported_claims": [
                        "Batch evaluation preserves verified chunk-level RAG traces."
                    ],
                    "has_claim_support": True,
                },
                "high_value_excerpts": [chunk.text],
                "missing_details": [],
                "writer_instruction": "Use this evidence for the covered claim.",
            }
        ],
        "claims.json": {},
        "rule_flags.json": [],
        "red_verdicts.json": [],
        "revision_actions.json": [
            {
                "claim_id": "CO_BATCH",
                "action": "keep",
                "required_action": "keep_with_citation",
                "chunk_ids": [chunk.chunk_id],
                "rationale": "Claim is already bound to valid chunk evidence.",
            }
        ],
        "active_search_trace.json": verified_active_search_trace_payload(),
        "iterative_retrieval_trace.json": verified_iterative_retrieval_trace_payload(
            chunk.chunk_id
        ),
        "task_evidence_trace.json": [
            {
                "task_id": "T_BATCH",
                "task_brief": "Verify batch traceability.",
                "coverage_ids": ["COV_BATCH"],
                "queries": ["verified batch trace"],
                "retrieved_chunk_count": 1,
                "eligible_chunk_count": 1,
                "writer_selected_chunk_count": 1,
                "cited_chunk_count": 1,
                "claim_bound_chunk_count": 1,
                "coverage_gap_before": [],
                "coverage_gap_after": [],
                "duplicate_with_tasks": [],
                "selected_chunk_ids": [chunk.chunk_id],
                "selected_evidence_ids": [],
            }
        ],
        "task_evidence_metrics.json": {
            "task_count": 1,
            "avg_queries_per_task": 1.0,
            "retrieved_chunks_per_task": 1.0,
            "selected_chunks_per_task": 1.0,
            "cited_chunks_per_task": 1.0,
            "task_evidence_precision": 1.0,
            "coverage_gap_count_before_repair": 0,
            "coverage_gap_count_after_repair": 0,
            "duplicate_task_ratio": 0.0,
        },
        "run_manifest.json": {
            "run_id": "run-batch",
            "config_snapshot": verified_config_snapshot(),
        },
        "citation_render_trace.json": {
            "citation_marker_count": 1,
            "valid_citation_marker_count": 1,
            "invalid_citation_marker_count": 0,
            "citation_validity_rate": 1.0,
            "invalid_markers": [],
            "cited_chunk_ids": [chunk.chunk_id],
            "cited_document_ids": [chunk.document_id],
            "cited_domain_count": 1,
        },
        "claim_evidence_bindings.json": [
            {
                "claim_id": "CLAIM_BATCH",
                "binding_method": "citation_marker",
                "bound_evidence": [chunk.chunk_id],
            }
        ],
        "red_blue_audit.json": {
            "summary": {
                "claims_requiring_citation": 1,
                "claims_bound_by_marker": 1,
                "claims_bound_by_retriever": 0,
                "claims_bound_by_legacy": 0,
                "claims_bound_by_active_search": 0,
                "claims_without_binding": 0,
                "binding_method_counts": {"citation_marker": 1},
                "unsupported_before_repair": 1,
                "unsupported_after_repair": 0,
                "weakly_supported_before_repair": 0,
                "weakly_supported_after_repair": 0,
                "claims_deleted": 0,
                "claims_downgraded": 0,
                "claims_repaired_with_new_evidence": 1,
                "gap_repair_attempt_count": 0,
                "gap_repair_success_count": 0,
                "gap_repair_success_rate": 0.0,
            }
        },
    }
    for name, payload in payloads.items():
        (trace_dir / name).write_text(json.dumps(payload), encoding="utf-8")


def test_eval_rag_evidence_batch_exports_v3_groups_and_verified_trace_status(tmp_path):
    module = load_batch_module()
    trace_dir = tmp_path / "trace"
    run_id = "run-batch"
    chunk = seed_verified_trace(trace_dir, run_id)
    write_verified_artifacts(trace_dir, chunk, run_id=run_id)

    with tempfile.TemporaryDirectory() as tmp_dir:
        results = module._evaluate_db(
            db_path=trace_dir / "evidence.db",
            tmp_root=Path(tmp_dir),
            index=0,
            include_empty=False,
        )

    summary = module._summarize_results(results, db_count=1)

    assert len(results) == 1
    result = results[0]
    assert result["status"] == "evaluated"
    assert result["verified_trace_valid"] is True
    assert result["verified_trace_missing_count"] == 0
    assert result["verified_trace_check"]["is_valid_verified_trace"] is True
    assert result["metrics"]["claims_repaired_with_new_evidence"] == 1
    assert result["metrics"]["raw_candidate_count"] == 1
    assert result["compression_drop_metrics"]["dropped_by_low_score"] == 1
    assert result["compression_drop_metrics"]["dropped_by_writer_budget"] == 1
    assert result["task_evidence_metrics"]["task_evidence_precision"] == 1.0
    assert summary["verified_trace_valid_count"] == 1
    assert summary["verified_trace_incomplete_count"] == 0
    assert (
        summary["v3_macro_average_fulltext_rag_metrics_by_group"]["repair"][
            "claims_repaired_with_new_evidence"
        ]
        == 1.0
    )
    assert (
        summary["v3_macro_average_fulltext_rag_metrics_by_group"]["repair"][
            "weakly_supported_before_repair"
        ]
        == 0.0
    )
    assert (
        summary["v3_macro_average_fulltext_rag_metrics_by_group"]["source_gate"][
            "raw_candidate_count"
        ]
        == 1.0
    )
    assert (
        summary["v3_macro_average_fulltext_rag_metrics_by_group"]["evidence_funnel"][
            "dropped_by_low_score"
        ]
        == 1.0
    )
    assert (
        summary["v3_macro_average_fulltext_rag_metrics_by_group"]["task_evidence"][
            "task_evidence_precision"
        ]
        == 1.0
    )
