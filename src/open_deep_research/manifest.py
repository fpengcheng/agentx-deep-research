"""Unified run manifest for AgentX v2 artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from open_deep_research.configuration import Configuration

V2_ARTIFACT_FILES = [
    "coverage_plan.json",
    "dag_plan.json",
    "task_plan.json",
    "initial_task_plan.json",
    "dynamic_task_plan.json",
    "dag_revision_history.json",
    "dynamic_dag_trace.json",
    "dynamic_events.json",
    "repair_policy_trace.json",
    "dynamic_scheduler_trace.json",
    "coverage_depth_trace.json",
    "coverage_recheck_trace.json",
    "evidence_gap_notes.json",
    "dag_task_trace.json",
    "dag_execution_summary.json",
    "budget_trace.json",
    "model_usage_trace.json",
    "dag_final_context.md",
    "retrieval_trace.json",
    "retrieval_broker_trace.json",
    "source_routing_trace.json",
    "provider_health_trace.json",
    "provider_error_trace.json",
    "fallback_trace.json",
    "task_evidence_trace.json",
    "task_evidence_metrics.json",
    "evidence_canonicalization_trace.json",
    "contradiction_memory_trace.json",
    "ingestion_trace.json",
    "chunk_quality_trace.json",
    "compression_trace.json",
    "evidence_summary.json",
    "evidence.db",
    "coverage_trace.json",
    "gap_retrieval_trace.json",
    "gap_repair_summary.json",
    "synthesis_findings.json",
    "synthesis_trace.json",
    "insight_plan.json",
    "insight_cards.json",
    "insight_card_check_trace.json",
    "writer_argument_input.json",
    "race_insight_preflight.json",
    "writer_revision_trace.json",
    "claims.json",
    "claim_evidence_outline.json",
    "claim_support_sets.json",
    "claim_evidence_bindings.json",
    "citation_render_trace.json",
    "final_report_input_findings.md",
    "final_report_coverage_map.json",
    "coverage_evidence_pack.json",
    "retrieval_context.json",
    "coverage_claim_alignment_trace.json",
    "writer_trace.json",
    "rag_metrics.json",
    "red_blue_audit.json",
    "active_search_trace.json",
    "iterative_retrieval_trace.json",
    "eval_summary.json",
    "canonical_effective_config.json",
    "resolved_model_matrix.json",
    "artifact_manifest.json",
]

CONFIG_SNAPSHOT_FIELDS = [
    "enable_dag_research_planning",
    "enable_coverage_planner",
    "enable_coverage_checker",
    "enable_retrieval_broker",
    "enable_provider_reliability_policy",
    "enable_memory_recall",
    "enable_cross_run_memory",
    "enable_gap_repair",
    "enable_synthesis_engine",
    "enable_coverage_aware_writer",
    "enable_dynamic_research_dag",
    "max_dynamic_revisions",
    "max_total_dynamic_tasks",
    "max_total_tasks",
    "max_queries_per_coverage",
    "max_new_evidence_per_coverage",
    "min_coverage_improvement",
    "enable_targeted_repair",
    "enable_full_replan",
    "dynamic_repair_high_priority_only",
    "dynamic_repair_require_budget",
    "dynamic_repair_stop_after_failed_attempts",
    "enable_pro_final_writer",
    "enable_pro_summarization",
    "enable_run_manifest",
    "summarization_model",
    "summarization_model_max_tokens",
    "summarization_timeout_seconds",
    "final_report_model",
    "final_writer_fallback_model",
    "final_report_max_tokens",
    "final_report_model_max_tokens",
    "final_report_context_budget",
    "final_report_timeout_seconds",
    "enable_insight_layer",
    "enable_insight_plan",
    "enable_insight_cards",
    "enable_insight_card_self_check",
    "enable_insight_preflight",
    "enable_insight_one_shot_revision",
    "max_insight_cards",
    "max_card_refine_rounds",
    "max_preflight_revision_rounds",
    "retrieval_source_families",
    "search_provider_chain",
    "search_api",
    "provider_retry_attempts",
    "provider_timeout_seconds",
    "max_dag_tasks",
    "max_dag_concurrency",
    "max_results_per_source_family",
    "memory_recall_top_k",
    "memory_stale_after_days",
    "max_gap_repair_items",
    "red_blue_enabled",
    "red_blue_mode",
    "rag_profile",
    "enable_fulltext_ingestion",
    "enable_chunk_level_evidence",
    "enable_hybrid_retrieval",
    "enable_evidence_evaluator",
    "enable_evidence_sufficiency_judge",
    "enable_iterative_task_retrieval",
    "enable_claim_evidence_outline",
    "enable_claim_bound_writer",
    "enable_claim_level_verifier",
    "enable_claim_level_gap_repair",
    "enable_rag_metrics_export",
    "enable_structured_document_blocks",
    "enable_adapter",
    "parser_validation",
    "enable_html_parser_ensemble",
    "enable_pdf_parser_router",
    "enable_grobid_parser",
    "grobid_server_url",
    "enable_marker_parser",
    "marker_command",
    "pdf_max_pages",
    "pdf_max_bytes",
    "pdf_enable_ocr",
    "enable_deepdoc_parser",
    "enable_block_cleaning",
    "block_cleaning_mode",
    "enable_media_context",
    "enable_child_delimiter_split",
    "enable_position_propagation",
    "enable_vlm_media_enhancement",
    "vlm_provider",
    "vlm_model",
    "vlm_base_url",
    "vlm_api_key_env",
    "vlm_timeout_seconds",
    "vlm_temperature",
    "vlm_max_tokens",
    "vlm_max_media_per_document",
    "enable_ingestion_quality_trace",
    "enable_adaptive_evidence_chunker",
    "enable_parent_child_chunks",
    "enable_sentence_window_metadata",
    "enable_table_aware_chunking",
    "enable_chunker_router",
    "chunking_method",
    "enable_title_hierarchy_chunking",
    "enable_paper_detection",
    "include_heading_in_title_chunks",
    "retrieval_ranking_profile",
    "enable_llm_reranker",
    "llm_reranker_model",
    "llm_reranker_api_base_url",
    "llm_reranker_top_n",
    "llm_reranker_excerpt_chars",
    "llm_reranker_max_tokens",
    "llm_reranker_timeout_seconds",
    "enable_retrieval_ablation_trace",
    "enable_retrieval_trace",
    "enable_toc_enhance",
    "enable_parent_expansion",
    "toc_top_n",
    "max_context_tokens",
    "include_scores_in_context",
    "disable_embedding_when_mock",
    "enable_compression_funnel_trace",
    "enable_source_gate_explain",
    "enable_coverage_aware_compression",
    "enable_claim_outline_trace",
    "enable_citation_render_trace",
    "include_page_numbers",
    "include_section_path",
    "include_bbox",
    "enable_llm_claim_extractor",
    "enable_verifier_before_after_metrics",
    "red_blue_enable_active_search",
    "red_blue_enable_iterative_retrieval",
    "red_blue_active_search_write_back",
    "max_claims_to_repair",
    "max_searches_per_claim",
    "max_total_active_search",
    "max_iterative_retrieval_rounds",
]


def build_config_snapshot(configurable: Configuration) -> dict[str, Any]:
    """Build a compact config snapshot for reproducibility."""

    snapshot: dict[str, Any] = {}
    for field in CONFIG_SNAPSHOT_FIELDS:
        value = getattr(configurable, field, None)
        if hasattr(value, "value"):
            value = value.value
        if field == "search_provider_chain" and isinstance(value, list):
            value = ",".join(str(item) for item in value)
        snapshot[field] = value
    return snapshot


def build_run_manifest(
    *,
    run_id: str,
    trace_dir: str | Path,
    configurable: Configuration,
    pipeline_version: str = "agentx_v2",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a manifest describing available artifacts for a DAG run."""

    base_dir = Path(trace_dir)
    artifacts = []
    for filename in V2_ARTIFACT_FILES:
        path = base_dir / filename
        artifacts.append(
            {
                "name": filename,
                "path": str(path),
                "status": "present" if path.exists() else "missing",
                "bytes": path.stat().st_size if path.exists() else 0,
            }
        )

    manifest = {
        "schema_version": "run_manifest_v1",
        "pipeline_version": pipeline_version,
        "run_id": run_id,
        "trace_dir": str(base_dir),
        "config_snapshot": build_config_snapshot(configurable),
        "artifacts": artifacts,
        "artifact_counts": {
            "present": sum(1 for artifact in artifacts if artifact["status"] == "present"),
            "missing": sum(1 for artifact in artifacts if artifact["status"] == "missing"),
        },
    }
    if extra:
        manifest["extra"] = extra
    return manifest


def write_run_manifest(manifest: dict[str, Any], output_path: str) -> Path:
    """Persist a unified run manifest."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
