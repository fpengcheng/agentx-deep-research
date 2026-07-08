import json
import os
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from open_deep_research.configuration import Configuration
from open_deep_research.deep_researcher import (
    _refresh_coverage_evidence_pack_claim_support,
)
from open_deep_research.evidence import (
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    RetrievalEventRecord,
)
from scripts.check_verified_rag_trace import (
    _claim_outline_artifact_status,
    _coverage_evidence_pack_status,
)


def now() -> str:
    return datetime.now(UTC).isoformat()


def verified_query_constraint_trace_payload() -> dict:
    return {
        "query": "verified RAG trace",
        "constraints": {
            "source_constraint": "none",
            "requires_peer_reviewed": False,
            "requires_journal_only": False,
            "requires_official_source": True,
            "requires_recent": False,
            "requires_code": False,
            "requires_local_files": False,
            "allowed_source_families": ["official_doc", "company_doc"],
            "blocked_source_families": ["low_quality_web", "content_farm"],
            "rationale": "Task wording requests official/protocol documentation.",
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
                    "provider_order": 0,
                    "fallback_provider": False,
                    "attempts": [
                        {
                            "attempt": 1,
                            "status": "success",
                            "result_count": 1,
                        }
                    ],
                    "status": "success",
                    "source_count": 1,
                    "effective_source_count": 1,
                }
            ],
            "fallback_used": False,
            "provider_query": "verified RAG trace",
            "query_was_truncated": False,
            "search_errors": [],
            "retrieval_broker_trace": {},
        },
        "rationale": (
            "Full-text ingestion persisted explicit query constraints, source policy, "
            "and provider routing metadata for this retrieval event."
        ),
    }


def seed_verified_trace(store: EvidenceStore, run_id: str) -> EvidenceChunkRecord:
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_V3",
        canonical_url="https://example.com/v3",
        original_url="https://example.com/v3",
        title="Verified RAG Trace",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-v3-doc",
        parser_version="test",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_V3_C0001",
        document_id=document.document_id,
        text="Verified RAG traces bind final claims to document-backed chunks.",
        section_title="Trace",
        page_num=1,
        char_start=0,
        char_end=64,
        token_count=9,
        chunk_hash="hash-v3-chunk",
        created_at=timestamp,
    )
    store.write_document(document)
    store.write_chunks([chunk])
    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id="RET_V3",
            run_id=run_id,
            task_id="T_V3",
            query="verified RAG trace",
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
                score_id="SCORE_V3",
                run_id=run_id,
                chunk_id=chunk.chunk_id,
                event_id="RET_V3",
                task_id="T_V3",
                final_score=0.9,
                final_rank=1,
                selected_stage="writer",
                selected_for_writer=True,
            )
        ]
    )
    claim = ClaimRecord(
        claim_id="CLAIM_V3",
        run_id=run_id,
        claim_text="Verified RAG traces bind final claims to document-backed chunks.",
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
        repair_round=0,
        pre_repair_label="supported",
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


TRACE_ARTIFACTS = [
    "rag_metrics.json",
    "ingestion_trace.json",
    "chunk_quality_trace.json",
    "compression_trace.json",
    "coverage_evidence_pack.json",
    "claim_evidence_outline.json",
    "citation_render_trace.json",
    "claims.json",
    "claim_evidence_bindings.json",
    "rule_flags.json",
    "red_verdicts.json",
    "revision_actions.json",
    "red_blue_audit.json",
    "active_search_trace.json",
    "iterative_retrieval_trace.json",
    "task_evidence_trace.json",
    "task_evidence_metrics.json",
    "run_manifest.json",
]


def verified_ingestion_trace_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    return [
        {
            "url": "https://example.com/v3",
            "canonical_url": "https://example.com/v3",
            "provider": "unit",
            "source_family_hint": "official_doc",
            "document_id": chunk.document_id,
            "content_type": "text/html",
            "parser_version": "test",
            "document_title": "Verified RAG Trace",
            "document_domain": "example.com",
            "document_source_family": "official_doc",
            "used_cached_document": False,
            "fetch_trace": {
                "url": "https://example.com/v3",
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
    ]


def verified_chunk_quality_trace_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    return [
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
    ]


def write_placeholder_trace_artifacts(
    trace_dir: Path,
    *,
    chunk: EvidenceChunkRecord,
) -> None:
    trace_dir.mkdir()
    for name in TRACE_ARTIFACTS:
        payload = (
            verified_task_evidence_metrics_payload()
            if name == "task_evidence_metrics.json"
            else verified_ingestion_trace_payload(chunk)
            if name == "ingestion_trace.json"
            else verified_chunk_quality_trace_payload(chunk)
            if name == "chunk_quality_trace.json"
            else verified_coverage_evidence_pack_payload(chunk)
            if name == "coverage_evidence_pack.json"
            else verified_task_evidence_trace_payload(chunk)
            if name == "task_evidence_trace.json"
            else verified_claim_evidence_outline_payload(chunk)
            if name == "claim_evidence_outline.json"
            else verified_active_search_trace_payload()
            if name == "active_search_trace.json"
            else verified_iterative_retrieval_trace_payload(chunk)
            if name == "iterative_retrieval_trace.json"
            else verified_revision_actions_payload(chunk)
            if name == "revision_actions.json"
            else {}
        )
        (trace_dir / name).write_text(json.dumps(payload), encoding="utf-8")


def verified_revision_actions_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    return [
        {
            "claim_id": "CLAIM_V3",
            "action": "VERIFY",
            "required_action": "keep_with_citation",
            "reason": "The claim is supported by cited chunk evidence.",
            "evidence_ids": [chunk.chunk_id],
        }
    ]


def verified_task_evidence_metrics_payload() -> dict:
    return {
        "task_count": 1,
        "avg_queries_per_task": 1.0,
        "retrieved_chunks_per_task": 1.0,
        "selected_chunks_per_task": 1.0,
        "cited_chunks_per_task": 1.0,
        "task_evidence_precision": 1.0,
        "coverage_gap_count_before_repair": 0,
        "coverage_gap_count_after_repair": 0,
        "duplicate_task_ratio": 0.0,
    }


def verified_task_evidence_trace_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    return [
        {
            "task_id": "T_V3",
            "task_brief": "Verify RAG traceability.",
            "coverage_ids": ["COV_TRACE"],
            "queries": ["verified RAG trace"],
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
    ]


def verified_active_search_trace_payload() -> dict:
    return {
        "enabled": True,
        "total_candidate_claims": 0,
        "searched_claims": 0,
        "records": [],
        "budget": {"stop_reason": "covered_by_iterative_retrieval"},
    }


def verified_iterative_retrieval_trace_payload(chunk: EvidenceChunkRecord) -> dict:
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
                        "claim_id": "CLAIM_V3",
                        "query": "verified RAG trace claim",
                        "search_provider_chain": ["local_mock"],
                        "retrieval_status": "success",
                        "new_evidence_ids": [chunk.chunk_id],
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


def verified_run_manifest_payload() -> dict:
    return {
        "config_snapshot": {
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
    }


def verified_run_manifest_payload_for_mode(mode: str) -> dict:
    payload = verified_run_manifest_payload()
    config = payload["config_snapshot"]
    config["red_blue_mode"] = mode
    if mode == "lite":
        config.pop("red_blue_enable_active_search", None)
        config.pop("red_blue_enable_iterative_retrieval", None)
        config.pop("red_blue_active_search_write_back", None)
    elif mode == "standard":
        config["red_blue_enable_active_search"] = True
        config["red_blue_active_search_write_back"] = True
        config.pop("red_blue_enable_iterative_retrieval", None)
    elif mode == "full":
        config["red_blue_enable_active_search"] = True
        config["red_blue_active_search_write_back"] = True
        config["red_blue_enable_iterative_retrieval"] = True
    else:
        raise ValueError(mode)
    return payload


def verified_claim_evidence_outline_payload(chunk: EvidenceChunkRecord) -> dict:
    return {
        "outline_id": "claim_outline:run-v3",
        "run_id": "run-v3",
        "items": [
            {
                "claim_id": "CO1",
                "claim_text": "Verified RAG traces bind final claims to chunks.",
                "action": "keep",
                "chunk_ids": [chunk.chunk_id],
                "evidence_ids": [],
                "risk_level": "medium",
                "required_evidence_count": 1,
                "coverage_ids": ["COV_TRACE"],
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
            "coverage_ids_covered": ["COV_TRACE"],
            "coverage_ids_missing": [],
        },
    }


def verified_coverage_evidence_pack_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    claim_text = "Verified RAG traces bind final claims to document-backed chunks."
    return [
        {
            "coverage_id": "COV_TRACE",
            "coverage_description": "Verify claim-to-source traceability.",
            "coverage_status": "covered",
            "coverage_depth_score": 0.9,
            "top_evidence": [
                {
                    "evidence_id": "E1",
                    "title": "Verified RAG Trace",
                    "source_url": "https://example.com/v3",
                    "source_family": "official_doc",
                    "evidence_quality": "high",
                    "excerpt": chunk.text,
                    "why_relevant": "Selected writer evidence linked to COV_TRACE.",
                    "supports": "Verify claim-to-source traceability.",
                    "chunk_id": chunk.chunk_id,
                    "parent_chunk_id": None,
                    "parent_context": claim_text,
                    "citation_anchor": {
                        "chunk_id": chunk.chunk_id,
                        "document_id": chunk.document_id,
                        "url": "https://example.com/v3",
                        "title": "Verified RAG Trace",
                        "section": "Trace",
                        "page": 1,
                    },
                    "citation_safe": True,
                    "source_quality_tier": "high",
                    "support_status": "supported",
                    "supported_claims": [claim_text],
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
                "supported_claims": [claim_text],
                "has_claim_support": True,
            },
            "high_value_excerpts": [chunk.text],
            "missing_details": [],
            "writer_instruction": "Use this evidence for the covered claim.",
        }
    ]


def verified_rag_metrics_payload() -> dict:
    return {
        "rag_profile": "dag_fulltext_claim_bound_verified",
        "fetch_success_rate": 1.0,
        "fetch_failure_rate": 0.0,
        "parser_success_rate": 1.0,
        "avg_fetch_time_ms": 0.0,
        "p95_fetch_time_ms": 0.0,
        "cache_hit_rate": 0.0,
        "content_type_distribution": {"text/html": 1},
        "oversized_document_count": 0,
        "html_low_content_ratio": 0.0,
        "pdf_empty_page_ratio_avg": 0.0,
        "clean_raw_ratio_avg": 1.0,
        "parser_warning_count": 0,
        "avg_chunk_tokens": 12.0,
        "p50_chunk_tokens": 12.0,
        "p95_chunk_tokens": 12.0,
        "low_content_chunk_ratio": 0.0,
        "duplicate_chunk_ratio": 0.0,
        "section_title_coverage": 1.0,
        "page_num_coverage": 1.0,
        "parent_chunk_count": 0,
        "child_chunk_count": 1,
        "table_chunk_count": 0,
        "block_integrity_avg": 1.0,
        "size_compliance_avg": 1.0,
        "retrieved_chunk_count": 1,
        "eligible_chunk_count": 1,
        "compressed_chunk_count": 1,
        "writer_selected_chunk_count": 1,
        "cited_chunk_count": 1,
        "claim_bound_chunk_count": 1,
        "dropped_by_low_content": 0,
        "dropped_by_source_constraint": 0,
        "dropped_by_source_family": 0,
        "dropped_by_low_score": 0,
        "dropped_by_mmr_redundancy": 0,
        "dropped_by_document_limit": 0,
        "dropped_by_domain_limit": 0,
        "dropped_by_writer_budget": 0,
        "citation_marker_count": 1,
        "valid_citation_marker_count": 1,
        "invalid_citation_marker_count": 0,
        "citation_validity_rate": 1.0,
        "source_compliance_rate": 1.0,
        "cited_document_count": 1,
        "cited_domain_count": 1,
        "raw_candidate_count": 1,
        "rejected_by_low_content": 0,
        "rejected_by_source_constraint": 0,
        "rejected_by_source_family": 0,
        "rejected_by_missing_metadata": 0,
        "eligible_candidate_count": 1,
        "source_gate_recall_loss_estimate": 0.0,
        "claim_count": 1,
        "supported_claim_count": 1,
        "partially_supported_claim_count": 0,
        "unsupported_claim_count": 0,
        "refuted_claim_count": 0,
        "claim_support_rate": 1.0,
        "unsupported_claim_rate": 0.0,
        "average_chunks_per_claim": 1.0,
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
        "gap_repair_attempt_count": 1,
        "gap_repair_success_count": 1,
        "gap_repair_success_rate": 1.0,
        "total_runtime_seconds": 0.0,
        "search_call_count": 1,
        "fetched_document_count": 1,
        "parsed_pdf_count": 0,
        "embedding_call_count": 1,
        "llm_call_count": 0,
        "verifier_call_count": 1,
        "active_search_call_count": 1,
        "token_usage": {},
    }


def verified_red_blue_audit_payload() -> dict:
    return {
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
            "gap_repair_attempt_count": 1,
            "gap_repair_success_count": 1,
            "gap_repair_success_rate": 1.0,
        }
    }


def verified_citation_trace_payload(chunk: EvidenceChunkRecord) -> dict:
    return {
        "citation_marker_count": 1,
        "valid_citation_marker_count": 1,
        "invalid_citation_marker_count": 0,
        "citation_validity_rate": 1.0,
        "invalid_markers": [],
        "cited_chunk_ids": [chunk.chunk_id],
        "cited_document_ids": [chunk.document_id],
        "cited_domain_count": 1,
    }


def verified_compression_trace_payload(chunk: EvidenceChunkRecord) -> list[dict]:
    return [
        {
            "trace_type": "chunk_compression_funnel",
            "task_id": "T_V3",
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
                    "dropped": [],
                },
                "after_mmr": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [],
                },
                "after_writer_limits": {
                    "count": 1,
                    "chunk_ids": [chunk.chunk_id],
                    "dropped": [],
                },
            },
        }
    ]


def test_verified_profile_expands_v3_rag_switches_without_changing_baseline():
    baseline = Configuration.from_runnable_config({"configurable": {}})
    verified = Configuration.from_runnable_config(
        {"configurable": {"rag_profile": "dag_fulltext_claim_bound_verified"}}
    )

    assert baseline.enable_structured_document_blocks is False
    assert baseline.enable_adaptive_evidence_chunker is False
    assert baseline.enable_claim_outline_trace is False
    assert verified.enable_structured_document_blocks is True
    assert verified.enable_html_parser_ensemble is True
    assert verified.enable_pdf_parser_router is True
    assert verified.enable_ingestion_quality_trace is True
    assert verified.enable_adaptive_evidence_chunker is True
    assert verified.enable_parent_child_chunks is True
    assert verified.enable_sentence_window_metadata is True
    assert verified.enable_table_aware_chunking is True
    assert verified.retrieval_ranking_profile == "auto"
    assert verified.enable_retrieval_ablation_trace is True
    assert verified.disable_embedding_when_mock is True
    assert verified.enable_compression_funnel_trace is True
    assert verified.enable_source_gate_explain is True
    assert verified.enable_coverage_aware_compression is True
    assert verified.enable_claim_outline_trace is True
    assert verified.enable_citation_render_trace is True
    assert verified.enable_verifier_before_after_metrics is True


def test_print_rag_profile_config_outputs_verified_switches():
    env = {**os.environ, "PYTHONPATH": "src"}
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/print_rag_profile_config.py",
            "--profile",
            "dag_fulltext_claim_bound_verified",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(completed.stdout)
    assert payload["enable_fulltext_ingestion"] is True
    assert payload["enable_chunk_level_evidence"] is True
    assert payload["enable_structured_document_blocks"] is True
    assert payload["enable_adaptive_evidence_chunker"] is True
    assert payload["enable_claim_bound_writer"] is True
    assert payload["enable_claim_level_verifier"] is True
    assert payload["red_blue_enable_active_search"] is True
    assert payload["red_blue_enable_iterative_retrieval"] is True
    assert payload["final_report_context_budget"] == 60000
    assert payload["final_report_timeout_seconds"] == 300.0


def test_check_verified_rag_trace_accepts_minimal_valid_trace(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    final_report = tmp_path / "final_report.md"
    final_report.write_text(
        f"Verified RAG traces bind claims to chunks [[cite:{chunk.chunk_id}]].",
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--final-report",
            str(final_report),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is True
    assert payload["documents"] == 1
    assert payload["evidence_chunks"] == 1
    assert payload["retrieval_events"] == 1
    assert payload["chunk_scores"] == 1
    assert payload["writer_selected_chunk_count"] == 1
    assert payload["citation_marker_count"] == 1
    assert payload["valid_citation_marker_count"] == 1
    assert payload["claims"] == 1
    assert payload["claim_support"] == 1
    assert payload["missing"] == []


def test_check_verified_rag_trace_reports_v3_metric_groups(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is True
    assert payload["verified_profile"] is True
    assert payload["metric_status"]["rag_metrics"]["chunk"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["evidence_funnel"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["citation"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["source_gate"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["claim_binding"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["claim_support"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["repair"]["complete"] is True
    assert payload["metric_status"]["rag_metrics"]["cost"]["complete"] is True
    assert payload["metric_status"]["ingestion_trace"]["complete"] is True
    assert payload["metric_status"]["ingestion_trace"]["success_count"] == 1
    assert payload["metric_status"]["chunk_quality_trace"]["complete"] is True
    assert payload["metric_status"]["chunk_quality_trace"]["entry_count"] == 1
    assert payload["metric_status"]["coverage_evidence_pack"]["complete"] is True
    assert payload["metric_status"]["coverage_evidence_pack"]["pack_count"] == 1
    assert payload["metric_status"]["coverage_evidence_pack"]["evidence_count"] == 1
    assert payload["metric_status"]["task_evidence_trace"]["complete"] is True
    assert payload["metric_status"]["task_evidence_trace"]["entry_count"] == 1
    assert payload["metric_status"]["citation_render_trace"]["citation_trace"][
        "complete"
    ] is True
    assert payload["metric_status"]["citation_invalid_reasons"]["complete"] is True
    assert payload["metric_status"]["claim_evidence_outline"]["complete"] is True
    assert payload["metric_status"]["claim_evidence_outline"]["item_count"] == 1
    assert payload["metric_status"]["claim_evidence_bindings"]["complete"] is True
    assert payload["metric_status"]["revision_actions"]["complete"] is True
    assert payload["metric_status"]["claim_support_trace"]["complete"] is True
    assert payload["metric_status"]["compression_trace"]["complete"] is True
    assert payload["metric_status"]["task_evidence_metrics"]["task_evidence"][
        "complete"
    ] is True
    assert payload["metric_status"]["active_search_trace"]["complete"] is True
    assert payload["metric_status"]["iterative_retrieval_trace"]["complete"] is True
    assert payload["metric_status"]["retrieval_events"]["complete"] is True
    assert payload["metric_status"]["verified_profile_config"]["complete"] is True
    assert (
        payload["metric_status"]["retrieval_events"][
            "missing_query_constraint_trace_count"
        ]
        == 0
    )
    assert payload["metric_status"]["retrieval_events"]["structure_issues"] == []
    assert payload["warnings"] == []


def test_check_verified_rag_trace_fails_when_coverage_pack_is_not_traceable(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    broken_pack = verified_coverage_evidence_pack_payload(chunk)
    broken_pack[0]["top_evidence"][0].pop("chunk_id")
    broken_pack[0]["top_evidence"][0].pop("citation_anchor")
    broken_pack[0]["top_evidence"][0]["supported_claims"] = []
    broken_pack[0]["evidence_coverage"]["has_claim_support"] = False
    broken_pack[0]["evidence_coverage"]["supported_claims"] = []
    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps(broken_pack),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert (
        "coverage_evidence_pack_missing_traceable_supported_evidence"
        in payload["missing"]
    )
    assert payload["metric_status"]["coverage_evidence_pack"]["complete"] is False
    assert (
        payload["metric_status"]["coverage_evidence_pack"][
            "non_traceable_evidence_count"
        ]
        == 1
    )
    assert (
        payload["metric_status"]["coverage_evidence_pack"][
            "evidence_without_supported_claims"
        ]
        == 1
    )
    assert (
        payload["metric_status"]["coverage_evidence_pack"]["schema_complete"]
        is False
    )
    assert (
        payload["metric_status"]["coverage_evidence_pack"]["traceability_complete"]
        is False
    )
    assert (
        payload["metric_status"]["coverage_evidence_pack"]["claim_binding_complete"]
        is False
    )


def test_coverage_evidence_pack_status_splits_claim_binding_from_schema(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    payload = verified_coverage_evidence_pack_payload(chunk)
    payload[0]["top_evidence"][0]["supported_claims"] = []
    payload[0]["evidence_coverage"]["has_claim_support"] = False
    payload[0]["evidence_coverage"]["supported_claims"] = []

    status = _coverage_evidence_pack_status(payload=payload, store=store)

    assert status["schema_complete"] is True
    assert status["traceability_complete"] is True
    assert status["claim_binding_complete"] is False
    assert status["complete"] is False
    assert status["evidence_without_supported_claims"] == 1
    assert status["coverage_without_claim_support"] == 1


def test_verified_checker_reports_metadata_only_chunk_diagnostics(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.add_evidence(
        task_id="task-legacy",
        query="legacy evidence",
        source_url="https://example.com/legacy",
        title="Legacy Evidence",
        chunk_text="Legacy writer-selected evidence with only metadata chunk identity.",
        summary="Legacy writer-selected evidence.",
        selected_for_writer=True,
        evidence_quality="high",
        metadata={
            "chunk_id": "DOC_LEGACY_C0001",
            "document_id": "DOC_LEGACY",
            "citation_safe": True,
        },
    )

    outline_status = _claim_outline_artifact_status(
        payload={
            "outline_id": "claim_outline:legacy",
            "run_id": "run-legacy",
            "items": [
                {
                    "claim_id": "CO1",
                    "claim_text": "Legacy metadata-only chunks are diagnostic only.",
                    "action": "keep",
                    "chunk_ids": ["DOC_LEGACY_C0001"],
                    "risk_level": "medium",
                    "required_evidence_count": 1,
                    "coverage_ids": ["COV_LEGACY"],
                    "section_hint": "Trace",
                    "rationale": "Bound to legacy evidence metadata.",
                }
            ],
            "summary": {
                "keep_claim_count": 1,
                "drop_claim_count": 0,
                "repair_claim_count": 0,
                "claims_without_evidence": 0,
                "avg_chunks_per_keep_claim": 1.0,
                "coverage_ids_covered": ["COV_LEGACY"],
                "coverage_ids_missing": [],
            },
        },
        store=store,
    )
    assert outline_status["complete"] is False
    assert outline_status["unknown_chunk_ids"] == ["DOC_LEGACY_C0001"]
    assert outline_status["metadata_only_chunk_ids"] == ["DOC_LEGACY_C0001"]

    coverage_status = _coverage_evidence_pack_status(
        payload=[
            {
                "coverage_id": "COV_LEGACY",
                "coverage_description": "Legacy coverage.",
                "coverage_status": "covered",
                "coverage_depth_score": 0.9,
                "top_evidence": [
                    {
                        "evidence_id": "E1",
                        "title": "Legacy Evidence",
                        "source_url": "https://example.com/legacy",
                        "source_family": "official_doc",
                        "evidence_quality": "high",
                        "excerpt": "Legacy writer-selected evidence.",
                        "why_relevant": "Selected writer evidence.",
                        "supports": "Legacy coverage.",
                        "chunk_id": "DOC_LEGACY_C0001",
                        "citation_anchor": None,
                        "supported_claims": [],
                    }
                ],
                "evidence_coverage": {
                    "evidence_count": 1,
                    "strong_evidence_count": 1,
                    "traceable_evidence_count": 0,
                    "citation_safe_count": 1,
                    "unique_source_count": 1,
                    "support_status_counts": {"unverified": 1},
                    "supported_claims": [],
                    "has_claim_support": False,
                },
            }
        ],
        store=store,
    )
    assert coverage_status["complete"] is False
    assert coverage_status["traceability_complete"] is False
    assert coverage_status["evidence_id_resolved_count"] == 1
    assert coverage_status["metadata_only_chunk_ids"] == ["DOC_LEGACY_C0001"]


def test_materialize_writer_selected_evidence_chunks_creates_strict_trace_rows(
    tmp_path,
):
    run_id = "run-materialize"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.add_evidence(
        task_id="task-legacy",
        query="legacy evidence",
        source_url="https://example.com/legacy",
        title="Legacy Evidence",
        chunk_text="Legacy writer-selected evidence with metadata chunk identity.",
        summary="Legacy writer-selected evidence.",
        selected_for_writer=True,
        evidence_quality="high",
        metadata={
            "chunk_id": "DOC_LEGACY_C0001",
            "document_id": "DOC_LEGACY",
            "citation_safe": True,
            "source_family": "official_doc",
        },
    )

    before = store.export_rag_trace(run_id)
    assert before["counts"]["writer_selected_chunks"] == 0
    assert store.get_chunk("DOC_LEGACY_C0001") is None

    summary = store.materialize_writer_selected_evidence_chunks(run_id)

    assert summary["selected_evidence_count"] == 1
    assert summary["documents_created"] == 1
    assert summary["chunks_created"] == 1
    assert summary["chunk_scores_created"] == 1
    assert store.get_document("DOC_LEGACY") is not None
    assert store.get_chunk("DOC_LEGACY_C0001") is not None
    after = store.export_rag_trace(run_id)
    assert after["counts"]["writer_selected_chunks"] == 1


def test_refresh_coverage_pack_adds_verifier_backed_fallback_evidence(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    coverage_pack = [
        {
            "coverage_id": "COV_TRACE",
            "coverage_description": "Verify RAG claim traceability.",
            "coverage_status": "covered",
            "coverage_priority": "high",
            "coverage_depth_score": 0.8,
            "top_evidence": [
                {
                    "evidence_id": "E_LEGACY",
                    "title": "Unverified legacy evidence",
                    "source_url": "https://example.com/legacy",
                    "source_family": "web",
                    "evidence_quality": "high",
                    "excerpt": "Legacy evidence without a chunk anchor.",
                    "why_relevant": "Previously selected evidence.",
                    "supports": "Verify RAG claim traceability.",
                    "chunk_id": None,
                    "citation_anchor": None,
                    "supported_claims": [],
                    "support_status": "unverified",
                }
            ],
            "source_diversity": {"web": 1},
            "evidence_coverage": {
                "evidence_count": 1,
                "strong_evidence_count": 1,
                "traceable_evidence_count": 0,
                "citation_safe_count": 1,
                "unique_source_count": 1,
                "support_status_counts": {"unverified": 1},
                "supported_claims": [],
                "has_claim_support": False,
            },
            "high_value_excerpts": [],
            "missing_details": [],
            "writer_instruction": "Use verified evidence.",
        }
    ]

    refreshed = _refresh_coverage_evidence_pack_claim_support(
        coverage_evidence_pack=coverage_pack,
        store=store,
        run_id=run_id,
    )

    assert refreshed is not None
    pack = refreshed[0]
    assert pack["claim_alignment_status"] == "claim_supported"
    assert pack["evidence_coverage"]["has_claim_support"] is True
    assert pack["evidence_coverage"]["traceable_evidence_count"] == 1
    assert pack["evidence_coverage"]["support_status_counts"] == {"supported": 1}
    assert len(pack["top_evidence"]) == 1
    assert pack["top_evidence"][0]["chunk_id"] == chunk.chunk_id
    assert pack["top_evidence"][0]["citation_anchor"]["chunk_id"] == chunk.chunk_id
    assert pack["top_evidence"][0]["supported_claims"]
    assert len(pack["excluded_unverified_evidence"]) == 1


def test_check_verified_rag_trace_lite_warns_on_coverage_pack_claim_gap(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "active_search_trace.json").unlink()
    (trace_dir / "iterative_retrieval_trace.json").unlink()
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    weak_pack = verified_coverage_evidence_pack_payload(chunk)
    weak_pack[0]["top_evidence"][0]["supported_claims"] = []
    weak_pack[0]["evidence_coverage"]["has_claim_support"] = False
    weak_pack[0]["evidence_coverage"]["supported_claims"] = []
    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps(weak_pack),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload_for_mode("lite")),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is True
    assert payload["verified_requirement_level"] == "lite"
    assert (
        "coverage_evidence_pack_missing_traceable_supported_evidence"
        not in payload["missing"]
    )
    assert "coverage_evidence_pack_claim_binding_incomplete" in payload["warnings"]
    assert (
        payload["metric_status"]["coverage_evidence_pack"][
            "traceability_complete"
        ]
        is True
    )
    assert (
        payload["metric_status"]["coverage_evidence_pack"][
            "claim_binding_complete"
        ]
        is False
    )


def test_coverage_evidence_pack_status_allows_diagnostic_only_empty_pack(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    payload = verified_coverage_evidence_pack_payload(chunk)
    payload.append(
        {
            **payload[0],
            "coverage_id": "COV_DIAGNOSTIC",
            "top_evidence": [],
            "evidence_coverage": {
                **payload[0]["evidence_coverage"],
                "evidence_count": 0,
                "strong_evidence_count": 0,
                "traceable_evidence_count": 0,
                "citation_safe_count": 0,
                "unique_source_count": 0,
                "support_status_counts": {},
                "supported_claims": [],
                "has_claim_support": False,
            },
            "claim_alignment_status": "claim_supported",
            "diagnostic_related_claims": ["Diagnostic coverage touched by report."],
        }
    )

    status = _coverage_evidence_pack_status(payload=payload, store=store)

    assert status["schema_complete"] is True
    assert status["traceability_complete"] is True
    assert status["claim_binding_complete"] is True
    assert status["complete"] is True
    assert status["coverage_without_claim_support"] == 1


def test_check_verified_rag_trace_fails_when_revision_action_is_not_v3(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "revision_actions.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "action": "VERIFY",
                    "required_action": "VERIFY",
                    "reason": "legacy action leaked into v3 trace",
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "revision_actions_missing_valid_v3_required_action" in payload["missing"]
    assert payload["metric_status"]["revision_actions"]["complete"] is False
    assert payload["metric_status"]["revision_actions"]["invalid_required_actions"] == [
        "VERIFY"
    ]


def test_check_verified_rag_trace_fails_when_verified_metric_is_missing(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    rag_metrics = verified_rag_metrics_payload()
    rag_metrics.pop("claims_bound_by_marker")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(rag_metrics),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "rag_metrics:claim_binding:claims_bound_by_marker" in payload["missing"]


def test_check_verified_rag_trace_fails_when_chunk_quality_metric_is_missing(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    chunk_quality_trace = verified_chunk_quality_trace_payload(chunk)
    chunk_quality_trace[0]["quality"].pop("size_compliance")
    (trace_dir / "chunk_quality_trace.json").write_text(
        json.dumps(chunk_quality_trace),
        encoding="utf-8",
    )
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "chunk_quality_trace_missing_valid_chunk_quality_rows" in payload["missing"]
    assert payload["metric_status"]["chunk_quality_trace"][
        "missing_quality_fields"
    ] == ["size_compliance"]


def test_check_verified_rag_trace_fails_when_verified_manifest_switch_is_disabled(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    manifest = verified_run_manifest_payload()
    manifest["config_snapshot"]["enable_fulltext_ingestion"] = False
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "verified_profile_config_incomplete" in payload["missing"]
    assert payload["metric_status"]["verified_profile_config"]["complete"] is False
    assert payload["metric_status"]["verified_profile_config"]["mismatched"][
        "enable_fulltext_ingestion"
    ] == {"actual": False, "expected": True}


def test_check_verified_rag_trace_fails_when_invalid_citation_lacks_reason(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(
            {
                "citation_marker_count": 2,
                "valid_citation_marker_count": 1,
                "invalid_citation_marker_count": 1,
                "citation_validity_rate": 0.5,
                "invalid_markers": [{"marker": "fake"}],
                "cited_chunk_ids": [chunk.chunk_id],
                "cited_document_ids": [chunk.document_id],
                "cited_domain_count": 1,
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "citation_invalid_markers_missing_reason" in payload["missing"]
    assert payload["metric_status"]["citation_invalid_reasons"]["complete"] is False
    assert (
        payload["metric_status"]["citation_invalid_reasons"][
            "missing_invalid_marker_reason_count"
        ]
        == 1
    )


def test_check_verified_rag_trace_fails_when_claim_outline_is_empty(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "claim_evidence_outline.json").write_text("{}", encoding="utf-8")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "claim_evidence_outline_missing_valid_claim_items" in payload["missing"]
    assert payload["metric_status"]["claim_evidence_outline"]["complete"] is False


def test_check_verified_rag_trace_fails_when_claim_support_binding_is_missing(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    with sqlite3.connect(tmp_path / "evidence.db") as connection:
        connection.execute("UPDATE claim_support SET binding_method = NULL")
        connection.commit()
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "claim_support_trace_missing_binding_or_repair_fields" in payload["missing"]
    assert payload["metric_status"]["claim_support_trace"]["complete"] is False
    assert payload["metric_status"]["claim_support_trace"]["missing_binding_method"] == 1


def test_check_verified_rag_trace_fails_when_ingestion_trace_is_empty(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "ingestion_trace.json").write_text("{}", encoding="utf-8")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "ingestion_trace_missing_successful_fetch_trace" in payload["missing"]
    assert payload["metric_status"]["ingestion_trace"]["complete"] is False


def test_check_verified_rag_trace_fails_when_task_evidence_trace_is_empty(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "task_evidence_trace.json").write_text("[]", encoding="utf-8")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "task_evidence_trace_missing_valid_task_rows" in payload["missing"]
    assert payload["metric_status"]["task_evidence_trace"]["complete"] is False


def test_check_verified_rag_trace_fails_when_compression_funnel_is_missing(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text("{}", encoding="utf-8")
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "compression_trace_missing_chunk_funnel" in payload["missing"]


def test_check_verified_rag_trace_fails_when_compression_drop_reason_is_missing(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    compression_trace = verified_compression_trace_payload(chunk)
    compression_trace[0]["compression_funnel_trace"]["after_l1_score"]["dropped"] = [
        {"chunk_id": "DROPPED_WITHOUT_REASON"}
    ]
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(compression_trace),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "compression_trace_missing_stage_details" in payload["missing"]
    assert payload["metric_status"]["compression_trace"]["complete"] is False
    assert (
        "0:after_l1_score:dropped:0:missing_reason"
        in payload["metric_status"]["compression_trace"]["missing_stage_details"]
    )


def test_check_verified_rag_trace_fails_when_retrieval_constraint_trace_is_missing(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    with sqlite3.connect(tmp_path / "evidence.db") as connection:
        connection.execute("UPDATE retrieval_events SET metadata_json = '{}'")
        connection.commit()
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "retrieval_events_missing_query_constraint_trace" in payload["missing"]
    assert (
        payload["metric_status"]["retrieval_events"][
            "missing_query_constraint_trace_count"
        ]
        == 1
    )


def test_check_verified_rag_trace_fails_when_provider_routing_trace_is_incomplete(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    trace = verified_query_constraint_trace_payload()
    trace["provider_routing"].pop("provider_attempts")
    with sqlite3.connect(tmp_path / "evidence.db") as connection:
        connection.execute(
            "UPDATE retrieval_events SET metadata_json = ?",
            (json.dumps({"query_constraint_trace": trace}),),
        )
        connection.commit()
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "retrieval_events_missing_provider_routing_trace" in payload["missing"]
    assert (
        "RET_V3:missing_provider_attempts"
        in payload["metric_status"]["retrieval_events"]["structure_issues"]
    )


def test_check_verified_rag_trace_fails_when_rejected_candidate_lacks_reason(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    trace = verified_query_constraint_trace_payload()
    trace["constraints"]["source_constraint_filter_applied"] = True
    trace["constraints"]["source_constraint_filtered_count"] = 1
    trace["constraints"]["source_constraint_rejected_candidates"] = [
        {"url": "https://example.com/rejected", "source_family": "web"}
    ]
    with sqlite3.connect(tmp_path / "evidence.db") as connection:
        connection.execute(
            "UPDATE retrieval_events SET metadata_json = ?",
            (json.dumps({"query_constraint_trace": trace}),),
        )
        connection.commit()
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert "retrieval_events_missing_provider_routing_trace" in payload["missing"]
    assert (
        "RET_V3:rejected_candidate:0:missing_reason"
        in payload["metric_status"]["retrieval_events"]["structure_issues"]
    )


def test_check_verified_rag_trace_fails_when_active_search_trace_is_empty(tmp_path):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "active_search_trace.json").write_text("{}", encoding="utf-8")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "active_search_trace_missing_valid_repair_rows" in payload["missing"]
    assert payload["metric_status"]["active_search_trace"]["complete"] is False


def test_check_verified_rag_trace_lite_does_not_require_active_or_iterative_trace(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "active_search_trace.json").unlink()
    (trace_dir / "iterative_retrieval_trace.json").unlink()
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload_for_mode("lite")),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["verified_requirement_level"] == "lite"
    assert payload["is_valid_verified_trace"] is True
    assert "artifact:active_search_trace.json" not in payload["missing"]
    assert "artifact:iterative_retrieval_trace.json" not in payload["missing"]
    assert "active_search_trace_missing_valid_repair_rows" in payload["warnings"]
    assert "iterative_retrieval_trace_missing_valid_rounds" in payload["warnings"]


def test_check_verified_rag_trace_standard_does_not_require_iterative_trace(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    (trace_dir / "iterative_retrieval_trace.json").unlink()
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload_for_mode("standard")),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["verified_requirement_level"] == "standard"
    assert payload["is_valid_verified_trace"] is True
    assert "artifact:active_search_trace.json" not in payload["missing"]
    assert "artifact:iterative_retrieval_trace.json" not in payload["missing"]
    assert "iterative_retrieval_trace_missing_valid_rounds" in payload["warnings"]


def test_check_verified_rag_trace_fails_when_iterative_claim_trace_is_incomplete(
    tmp_path,
):
    run_id = "run-v3"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = seed_verified_trace(store, run_id)
    trace_dir = tmp_path / "trace"
    write_placeholder_trace_artifacts(trace_dir, chunk=chunk)
    iterative_trace = verified_iterative_retrieval_trace_payload(chunk)
    iterative_trace["rounds"][0]["claim_records"][0].pop("verdict_after_search")
    (trace_dir / "iterative_retrieval_trace.json").write_text(
        json.dumps(iterative_trace),
        encoding="utf-8",
    )
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(verified_rag_metrics_payload()),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(verified_red_blue_audit_payload()),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(verified_citation_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "compression_trace.json").write_text(
        json.dumps(verified_compression_trace_payload(chunk)),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_bindings.json").write_text(
        json.dumps(
            [
                {
                    "claim_id": "CLAIM_V3",
                    "binding_method": "citation_marker",
                    "bound_evidence": [chunk.chunk_id],
                }
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text(
        json.dumps(verified_run_manifest_payload()),
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": "src"}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/check_verified_rag_trace.py",
            "--db",
            str(tmp_path / "evidence.db"),
            "--run-id",
            run_id,
            "--trace-dir",
            str(trace_dir),
            "--strict",
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["is_valid_verified_trace"] is False
    assert "iterative_retrieval_trace_missing_valid_rounds" in payload["missing"]
    assert payload["metric_status"]["iterative_retrieval_trace"]["complete"] is False
    assert (
        "1:CLAIM_V3:verdict_after_search"
        in payload["metric_status"]["iterative_retrieval_trace"][
            "missing_claim_record_fields"
        ]
    )
