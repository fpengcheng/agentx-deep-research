"""Check whether an evidence database contains a minimal verified RAG trace."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verified_profile_contract import (
    CHECKER_TRACE_ARTIFACTS,
    VERIFIED_PROFILE,
    infer_verified_requirement_level,
    is_verified_profile_config,
    required_checker_trace_artifacts,
    requires_verified_level,
)
from open_deep_research.writer.citation_renderer import render_chunk_citations

REQUIRED_COUNT_FIELDS = [
    "documents",
    "evidence_chunks",
    "retrieval_events",
    "chunk_scores",
    "writer_selected_chunk_count",
    "claims",
    "claim_support",
]

RAG_METRIC_FIELD_GROUPS = {
    "ingestion": [
        "fetch_success_rate",
        "fetch_failure_rate",
        "parser_success_rate",
        "avg_fetch_time_ms",
        "p95_fetch_time_ms",
        "cache_hit_rate",
        "content_type_distribution",
        "oversized_document_count",
        "html_low_content_ratio",
        "pdf_empty_page_ratio_avg",
        "clean_raw_ratio_avg",
        "parser_warning_count",
    ],
    "chunk": [
        "avg_chunk_tokens",
        "p50_chunk_tokens",
        "p95_chunk_tokens",
        "low_content_chunk_ratio",
        "duplicate_chunk_ratio",
        "section_title_coverage",
        "page_num_coverage",
        "parent_chunk_count",
        "child_chunk_count",
        "table_chunk_count",
        "block_integrity_avg",
        "size_compliance_avg",
    ],
    "evidence_funnel": [
        "retrieved_chunk_count",
        "eligible_chunk_count",
        "compressed_chunk_count",
        "writer_selected_chunk_count",
        "cited_chunk_count",
        "claim_bound_chunk_count",
        "dropped_by_low_content",
        "dropped_by_source_constraint",
        "dropped_by_source_family",
        "dropped_by_low_score",
        "dropped_by_mmr_redundancy",
        "dropped_by_document_limit",
        "dropped_by_domain_limit",
        "dropped_by_writer_budget",
    ],
    "citation": [
        "citation_marker_count",
        "valid_citation_marker_count",
        "invalid_citation_marker_count",
        "citation_validity_rate",
        "source_compliance_rate",
        "cited_document_count",
        "cited_domain_count",
    ],
    "source_gate": [
        "raw_candidate_count",
        "rejected_by_low_content",
        "rejected_by_source_constraint",
        "rejected_by_source_family",
        "rejected_by_missing_metadata",
        "eligible_candidate_count",
        "source_gate_recall_loss_estimate",
    ],
    "claim_binding": [
        "claims_requiring_citation",
        "claims_bound_by_marker",
        "claims_bound_by_retriever",
        "claims_bound_by_legacy",
        "claims_bound_by_active_search",
        "claims_without_binding",
        "binding_method_counts",
    ],
    "claim_support": [
        "claim_count",
        "claims_requiring_citation",
        "supported_claim_count",
        "partially_supported_claim_count",
        "unsupported_claim_count",
        "refuted_claim_count",
        "claim_support_rate",
        "unsupported_claim_rate",
        "average_chunks_per_claim",
    ],
    "repair": [
        "unsupported_before_repair",
        "unsupported_after_repair",
        "weakly_supported_before_repair",
        "weakly_supported_after_repair",
        "claims_deleted",
        "claims_downgraded",
        "claims_repaired_with_new_evidence",
        "gap_repair_attempt_count",
        "gap_repair_success_count",
        "gap_repair_success_rate",
    ],
    "cost": [
        "total_runtime_seconds",
        "search_call_count",
        "fetched_document_count",
        "parsed_pdf_count",
        "embedding_call_count",
        "llm_call_count",
        "verifier_call_count",
        "active_search_call_count",
        "token_usage",
    ],
}

AUDIT_SUMMARY_FIELD_GROUPS = {
    "claim_binding": RAG_METRIC_FIELD_GROUPS["claim_binding"],
    "repair": RAG_METRIC_FIELD_GROUPS["repair"],
}

CITATION_TRACE_FIELDS = [
    "citation_marker_count",
    "valid_citation_marker_count",
    "invalid_citation_marker_count",
    "citation_validity_rate",
    "invalid_markers",
    "cited_chunk_ids",
    "cited_document_ids",
    "cited_domain_count",
]

CLAIM_OUTLINE_ITEM_REQUIRED_FIELDS = [
    "claim_id",
    "claim_text",
    "action",
    "risk_level",
    "required_evidence_count",
    "chunk_ids",
    "coverage_ids",
    "section_hint",
    "rationale",
]

CLAIM_OUTLINE_SUMMARY_FIELDS = [
    "keep_claim_count",
    "drop_claim_count",
    "repair_claim_count",
    "claims_without_evidence",
    "avg_chunks_per_keep_claim",
    "coverage_ids_covered",
    "coverage_ids_missing",
]

CLAIM_OUTLINE_TOP_LEVEL_FIELDS = ["outline_id", "run_id", "items", "summary"]

CLAIM_SUPPORT_SET_TOP_LEVEL_FIELDS = [
    "schema_version",
    "run_id",
    "builder",
    "support_sets",
    "summary",
]

CLAIM_SUPPORT_SET_REQUIRED_FIELDS = [
    "support_set_id",
    "claim_id",
    "claim_text",
    "claim_type",
    "support_status",
    "primary_evidence",
    "supporting_evidence",
    "citation_markers",
]

CLAIM_SUPPORT_EVIDENCE_REQUIRED_FIELDS = [
    "chunk_id",
    "role",
    "support_status",
    "excerpt",
]

CLAIM_SUPPORT_SET_SUMMARY_FIELDS = [
    "support_set_count",
    "claim_count",
    "primary_evidence_count",
    "supporting_evidence_count",
]

COMPRESSION_FUNNEL_STAGES = [
    "retrieved",
    "after_source_gate",
    "after_l1_score",
    "after_mmr",
    "after_writer_limits",
]

COMPRESSION_DROP_STAGES = [
    "after_source_gate",
    "after_l1_score",
    "after_mmr",
    "after_writer_limits",
]

TASK_EVIDENCE_METRIC_FIELDS = [
    "task_count",
    "avg_queries_per_task",
    "retrieved_chunks_per_task",
    "selected_chunks_per_task",
    "cited_chunks_per_task",
    "task_evidence_precision",
    "coverage_gap_count_before_repair",
    "coverage_gap_count_after_repair",
    "duplicate_task_ratio",
]

TASK_EVIDENCE_TRACE_REQUIRED_FIELDS = [
    "task_id",
    "task_brief",
    "coverage_ids",
    "queries",
    "retrieved_chunk_count",
    "eligible_chunk_count",
    "writer_selected_chunk_count",
    "cited_chunk_count",
    "claim_bound_chunk_count",
    "coverage_gap_before",
    "coverage_gap_after",
    "duplicate_with_tasks",
]

ACTIVE_SEARCH_TRACE_REQUIRED_FIELDS = [
    "enabled",
    "total_candidate_claims",
    "searched_claims",
    "records",
    "budget",
]

ACTIVE_SEARCH_RECORD_REQUIRED_FIELDS = [
    "claim_id",
    "query",
    "retrieval_status",
    "new_evidence_ids",
    "repair_reason",
    "source_stage",
]

BLUE_ACTIONS = {
    "keep_with_citation",
    "downgrade_claim",
    "delete_claim",
    "repair_with_new_evidence",
}

ITERATIVE_RETRIEVAL_TRACE_REQUIRED_FIELDS = [
    "enabled",
    "total_rounds",
    "total_searched_claims",
    "stop_reason",
    "rounds",
]

ITERATIVE_RETRIEVAL_ROUND_REQUIRED_FIELDS = [
    "round_index",
    "query_count",
    "claim_records",
    "latency_seconds",
    "stop_reason",
]

ITERATIVE_RETRIEVAL_CLAIM_REQUIRED_FIELDS = [
    "claim_id",
    "query",
    "retrieval_status",
    "new_evidence_ids",
    "repair_reason",
    "source_stage",
    "verdict_before_search",
    "verdict_after_search",
]

INGESTION_TRACE_REQUIRED_FIELDS = [
    "url",
    "document_id",
    "content_type",
    "used_cached_document",
    "fetch_trace",
    "fetch_time_ms",
    "raw_size_bytes",
    "cache_hit",
    "status",
    "chunk_count",
    "chunk_ids",
]

CHUNK_QUALITY_TRACE_REQUIRED_FIELDS = [
    "document_id",
    "chunk_id",
    "token_count",
    "section_title",
    "used_cached_document",
    "quality",
    "low_content",
]

CHUNK_QUALITY_REQUIRED_FIELDS = [
    "size_compliance",
    "block_integrity",
    "section_coherence",
    "overlap_ratio",
    "duplicate_ratio",
    "citation_density",
    "numeric_density",
    "low_content",
]

CHUNK_QUALITY_NUMERIC_FIELDS = [
    "size_compliance",
    "block_integrity",
    "section_coherence",
    "overlap_ratio",
    "duplicate_ratio",
    "citation_density",
    "numeric_density",
]

COVERAGE_EVIDENCE_PACK_REQUIRED_FIELDS = [
    "coverage_id",
    "coverage_description",
    "coverage_status",
    "top_evidence",
    "source_diversity",
    "evidence_coverage",
    "writer_instruction",
]

COVERAGE_EVIDENCE_REQUIRED_FIELDS = [
    "evidence_id",
    "title",
    "source_family",
    "evidence_quality",
    "excerpt",
    "supports",
    "chunk_id",
    "citation_anchor",
    "citation_safe",
    "source_quality_tier",
    "support_status",
    "supported_claims",
]

COVERAGE_EVIDENCE_COVERAGE_FIELDS = [
    "evidence_count",
    "strong_evidence_count",
    "traceable_evidence_count",
    "citation_safe_count",
    "unique_source_count",
    "support_status_counts",
    "supported_claims",
    "has_claim_support",
]

CLAIM_SUPPORT_METADATA_FIELDS = [
    "citation_alignment_status",
    "source_compliance_status",
    "source_compliance_reasons",
]

VERIFIED_PROFILE_REQUIRED_CONFIG = {
    "rag_profile": VERIFIED_PROFILE,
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

VERIFIED_BASE_REQUIRED_CONFIG = {
    field: expected
    for field, expected in VERIFIED_PROFILE_REQUIRED_CONFIG.items()
    if field
    not in {
        "red_blue_mode",
        "red_blue_enable_active_search",
        "red_blue_enable_iterative_retrieval",
        "red_blue_active_search_write_back",
    }
}

TRACE_ARTIFACTS = CHECKER_TRACE_ARTIFACTS


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Path to evidence.db")
    parser.add_argument("--run-id", required=True, help="Run/thread id to inspect")
    parser.add_argument(
        "--final-report",
        help="Optional final report markdown file with [[cite:CHUNK_ID]] markers.",
    )
    parser.add_argument(
        "--trace-dir",
        help="Optional trace artifact directory to check for required verified-run files.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero when the verified trace is incomplete.",
    )
    return parser.parse_args()


def _load_final_report(args: argparse.Namespace) -> str:
    if not args.final_report:
        return ""
    return Path(args.final_report).read_text(encoding="utf-8")


def _load_json(path: Path) -> dict[str, Any] | list[Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        return {"_invalid_json": True, "_path": str(path)}


def _load_citation_trace(trace_dir: Path | None) -> dict[str, Any]:
    if trace_dir is None:
        return {}
    path = _trace_artifact_path(trace_dir, "citation_render_trace.json")
    payload = _load_json(path) if path is not None else None
    return payload if isinstance(payload, dict) else {}


def _citation_counts(
    *,
    store: EvidenceStore,
    final_report: str,
    citation_trace: dict[str, Any],
) -> tuple[int, int]:
    marker_count = citation_trace.get("marker_count")
    valid_marker_count = citation_trace.get("valid_marker_count")
    if marker_count is None:
        marker_count = citation_trace.get("citation_marker_count")
    if valid_marker_count is None:
        valid_marker_count = citation_trace.get("valid_citation_marker_count")
    try:
        trace_counts = int(marker_count or 0), int(valid_marker_count or 0)
    except (TypeError, ValueError):
        trace_counts = (0, 0)

    if final_report:
        renderer_result = render_chunk_citations(final_report, store=store)
        if renderer_result.marker_count > 0 or trace_counts[0] <= 0:
            return renderer_result.marker_count, renderer_result.valid_marker_count
        return trace_counts

    return trace_counts


def _artifact_status(trace_dir: Path | None) -> dict[str, bool]:
    if trace_dir is None:
        return {}
    return {name: _trace_artifact_path(trace_dir, name) is not None for name in TRACE_ARTIFACTS}


def _trace_artifact_path(trace_dir: Path, name: str) -> Path | None:
    for base in (trace_dir, trace_dir.parent):
        candidate = base / name
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _missing_counts(summary: dict[str, Any]) -> list[str]:
    return [
        field
        for field in REQUIRED_COUNT_FIELDS
        if int(summary.get(field) or 0) <= 0
    ]


def _selected_evidence_count(store: EvidenceStore) -> int:
    return len(store.list_evidence(selected_for_writer_only=True))


def _evidence_rows_by_display_id(store: EvidenceStore) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in store.list_evidence(selected_for_writer_only=False):
        raw_id = row.get("id")
        if raw_id is None:
            continue
        id_text = str(raw_id)
        rows[id_text] = row
        rows[f"E{id_text}"] = row
    return rows


def _metadata_chunk_ids(store: EvidenceStore) -> set[str]:
    chunk_ids: set[str] = set()
    for row in store.list_evidence(selected_for_writer_only=False):
        metadata = row.get("metadata")
        if not isinstance(metadata, dict):
            continue
        raw_chunk_id = metadata.get("chunk_id")
        if raw_chunk_id:
            chunk_ids.add(str(raw_chunk_id))
    return chunk_ids


def _metric_group_status(
    *,
    payload: dict[str, Any],
    groups: dict[str, list[str]],
) -> dict[str, dict[str, Any]]:
    status: dict[str, dict[str, Any]] = {}
    for group_name, fields in groups.items():
        present = [field for field in fields if field in payload]
        missing = [field for field in fields if field not in payload]
        status[group_name] = {
            "present": present,
            "missing": missing,
            "complete": not missing,
        }
    return status


def _missing_from_group_status(
    *,
    prefix: str,
    group_status: dict[str, dict[str, Any]],
) -> list[str]:
    missing: list[str] = []
    for group_name, status in group_status.items():
        missing.extend(
            f"{prefix}:{group_name}:{field}"
            for field in status.get("missing", [])
        )
    return missing


def _is_verified_profile(rag_metrics: dict[str, Any], run_manifest: dict[str, Any]) -> bool:
    if rag_metrics.get("rag_profile") == VERIFIED_PROFILE:
        return True
    return is_verified_profile_config(_run_manifest_config(run_manifest))


def _verified_requirement_level(
    rag_metrics: dict[str, Any],
    run_manifest: dict[str, Any],
) -> str:
    if not _is_verified_profile(rag_metrics, run_manifest):
        return "none"
    config = _run_manifest_config(run_manifest)
    return infer_verified_requirement_level(
        depth=str(config.get("depth") or ""),
        rag_profile=str(
            rag_metrics.get("rag_profile")
            or config.get("rag_profile")
            or run_manifest.get("rag_profile")
            or ""
        ),
        red_blue_mode=str(config.get("red_blue_mode") or ""),
        red_blue_enabled=config.get("red_blue_enabled"),
        active_search_enabled=config.get("red_blue_enable_active_search"),
        iterative_retrieval_enabled=config.get(
            "red_blue_enable_iterative_retrieval"
        ),
    )


def _requires_verified_level(actual_level: str, required_level: str) -> bool:
    return requires_verified_level(actual_level, required_level)


def _required_trace_artifacts_for_level(level: str) -> list[str]:
    return required_checker_trace_artifacts(level)


def _run_manifest_config(run_manifest: dict[str, Any]) -> dict[str, Any]:
    config = run_manifest.get("config_snapshot")
    if not isinstance(config, dict):
        config = run_manifest.get("configurable")
    return config if isinstance(config, dict) else {}


def _verified_profile_config_status(run_manifest: dict[str, Any]) -> dict[str, Any]:
    config = _run_manifest_config(run_manifest)
    red_blue_mode = str(config.get("red_blue_mode") or "").strip().lower()
    required_config = dict(VERIFIED_BASE_REQUIRED_CONFIG)
    if red_blue_mode in {"lite", "standard", "full"}:
        required_config["red_blue_mode"] = red_blue_mode
    if red_blue_mode in {"standard", "full"}:
        required_config["red_blue_enable_active_search"] = True
        required_config["red_blue_active_search_write_back"] = True
    if red_blue_mode == "full":
        required_config["red_blue_enable_iterative_retrieval"] = True
    missing = [
        field
        for field in required_config
        if field not in config
    ]
    mismatched = {
        field: {
            "expected": expected,
            "actual": config.get(field),
        }
        for field, expected in required_config.items()
        if field in config and config.get(field) != expected
    }
    return {
        "present": bool(config),
        "red_blue_mode": red_blue_mode or None,
        "required_field_count": len(required_config),
        "missing": missing,
        "mismatched": mismatched,
        "complete": bool(config) and not missing and not mismatched,
    }


def _citation_consistency_warnings(citation_payload: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    marker_count = _coerce_int(
        citation_payload.get("citation_marker_count", citation_payload.get("marker_count"))
    )
    valid_count = _coerce_int(
        citation_payload.get(
            "valid_citation_marker_count",
            citation_payload.get("valid_marker_count"),
        )
    )
    invalid_count = _coerce_int(
        citation_payload.get("invalid_citation_marker_count")
    )
    validity_rate = citation_payload.get("citation_validity_rate")
    if marker_count == 0 and validity_rate == 1.0:
        warnings.append("citation_validity_rate_is_1_when_marker_count_is_0")
    if marker_count > 0 and valid_count + invalid_count != marker_count:
        warnings.append("citation_marker_count_does_not_equal_valid_plus_invalid")
    return warnings


def _citation_invalid_reason_status(citation_payload: dict[str, Any]) -> dict[str, Any]:
    invalid_count = _coerce_int(
        citation_payload.get("invalid_citation_marker_count")
    )
    invalid_markers = citation_payload.get("invalid_markers")
    if not isinstance(invalid_markers, list):
        invalid_markers = []
    missing_reason_count = len(
        [
            marker
            for marker in invalid_markers
            if not isinstance(marker, dict) or not marker.get("reason")
        ]
    )
    missing_marker_count = max(0, invalid_count - len(invalid_markers))
    return {
        "invalid_citation_marker_count": invalid_count,
        "invalid_marker_detail_count": len(invalid_markers),
        "missing_invalid_marker_detail_count": missing_marker_count,
        "missing_invalid_marker_reason_count": missing_reason_count,
        "complete": invalid_count == 0
        or (
            len(invalid_markers) >= invalid_count
            and missing_reason_count == 0
        ),
    }


def _coerce_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _load_trace_payloads(trace_dir: Path | None) -> dict[str, Any]:
    if trace_dir is None:
        return {}
    payloads: dict[str, Any] = {}
    for name in [
        "rag_metrics.json",
        "red_blue_audit.json",
        "claim_evidence_bindings.json",
        "revision_actions.json",
        "claim_evidence_outline.json",
        "claim_support_sets.json",
        "ingestion_trace.json",
        "chunk_quality_trace.json",
        "compression_trace.json",
        "coverage_evidence_pack.json",
        "citation_render_trace.json",
        "task_evidence_trace.json",
        "task_evidence_metrics.json",
        "active_search_trace.json",
        "iterative_retrieval_trace.json",
        "run_manifest.json",
    ]:
        key = name.removesuffix(".json")
        path = _trace_artifact_path(trace_dir, name)
        payloads[key] = _load_json(path) if path is not None else None
    return payloads


def _binding_artifact_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {"present": False, "binding_count": 0, "missing_binding_method": 0}
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "binding_count": 0,
            "missing_binding_method": 0,
        }
    if isinstance(payload, dict):
        bindings = payload.get("bindings") or payload.get("claim_evidence_bindings") or []
    elif isinstance(payload, list):
        bindings = payload
    else:
        bindings = []
    if not isinstance(bindings, list):
        bindings = []
    missing_binding_method = len(
        [
            binding
            for binding in bindings
            if isinstance(binding, dict) and "binding_method" not in binding
        ]
    )
    return {
        "present": True,
        "binding_count": len(bindings),
        "missing_binding_method": missing_binding_method,
        "complete": bool(bindings) and missing_binding_method == 0,
    }


def _revision_action_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "action_count": 0,
            "missing_required_action": 0,
            "invalid_required_actions": [],
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "action_count": 0,
            "missing_required_action": 0,
            "invalid_required_actions": [],
            "complete": False,
        }
    if isinstance(payload, dict):
        actions = payload.get("actions") or payload.get("revision_actions") or []
    elif isinstance(payload, list):
        actions = payload
    else:
        actions = []
    if not isinstance(actions, list):
        actions = []
    missing_required_action = 0
    invalid_required_actions: list[str] = []
    for action in actions:
        if not isinstance(action, dict):
            continue
        required_action = action.get("required_action")
        if not required_action:
            missing_required_action += 1
            continue
        if str(required_action) not in BLUE_ACTIONS:
            invalid_required_actions.append(str(required_action))
    return {
        "present": True,
        "action_count": len(actions),
        "missing_required_action": missing_required_action,
        "invalid_required_actions": sorted(set(invalid_required_actions)),
        "complete": bool(actions)
        and missing_required_action == 0
        and not invalid_required_actions,
    }


def _claim_support_trace_status(supports: list[Any]) -> dict[str, Any]:
    missing_binding_method = len(
        [support for support in supports if not getattr(support, "binding_method", None)]
    )
    missing_repair_round = len(
        [support for support in supports if getattr(support, "repair_round", None) is None]
    )
    missing_pre_repair_label = len(
        [support for support in supports if not getattr(support, "pre_repair_label", None)]
    )
    missing_post_repair_label = len(
        [support for support in supports if not getattr(support, "post_repair_label", None)]
    )
    missing_metadata_fields = _claim_support_metadata_missing_fields(supports)
    return {
        "support_count": len(supports),
        "missing_binding_method": missing_binding_method,
        "missing_repair_round": missing_repair_round,
        "missing_pre_repair_label": missing_pre_repair_label,
        "missing_post_repair_label": missing_post_repair_label,
        "missing_metadata_fields": missing_metadata_fields,
        "complete": bool(supports)
        and missing_binding_method == 0
        and missing_repair_round == 0
        and missing_pre_repair_label == 0
        and missing_post_repair_label == 0
        and not missing_metadata_fields,
    }


def _claim_support_metadata_missing_fields(supports: list[Any]) -> list[str]:
    missing: list[str] = []
    for index, support in enumerate(supports):
        metadata = getattr(support, "metadata", None)
        if not isinstance(metadata, dict):
            metadata = {}
        support_id = getattr(support, "claim_id", None) or index
        for field in CLAIM_SUPPORT_METADATA_FIELDS:
            if field not in metadata:
                missing.append(f"{support_id}:{field}")
    return missing


def _claim_outline_artifact_status(
    *,
    payload: Any,
    store: EvidenceStore,
) -> dict[str, Any]:
    metadata_chunk_ids = _metadata_chunk_ids(store)
    if payload is None:
        return {
            "present": False,
            "item_count": 0,
            "missing_top_level_fields": CLAIM_OUTLINE_TOP_LEVEL_FIELDS,
            "missing_item_fields": CLAIM_OUTLINE_ITEM_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_OUTLINE_SUMMARY_FIELDS,
            "keep_items_without_chunks": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "item_count": 0,
            "missing_top_level_fields": CLAIM_OUTLINE_TOP_LEVEL_FIELDS,
            "missing_item_fields": CLAIM_OUTLINE_ITEM_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_OUTLINE_SUMMARY_FIELDS,
            "keep_items_without_chunks": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "complete": False,
        }
    if not isinstance(payload, dict):
        return {
            "present": True,
            "item_count": 0,
            "missing_top_level_fields": CLAIM_OUTLINE_TOP_LEVEL_FIELDS,
            "missing_item_fields": CLAIM_OUTLINE_ITEM_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_OUTLINE_SUMMARY_FIELDS,
            "keep_items_without_chunks": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "complete": False,
        }
    items = payload.get("items")
    if not isinstance(items, list):
        items = []
    item_dicts = [item for item in items if isinstance(item, dict)]
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    missing_top_level_fields = [
        field for field in CLAIM_OUTLINE_TOP_LEVEL_FIELDS if field not in payload
    ]
    missing_item_fields = sorted(
        {
            field
            for item in item_dicts
            for field in CLAIM_OUTLINE_ITEM_REQUIRED_FIELDS
            if field not in item
        }
    )
    missing_summary_fields = [
        field for field in CLAIM_OUTLINE_SUMMARY_FIELDS if field not in summary
    ]
    keep_items_without_chunks = len(
        [
            item
            for item in item_dicts
            if item.get("action") == "keep"
            and (
                not isinstance(item.get("chunk_ids"), list)
                or not item.get("chunk_ids")
            )
        ]
    )
    unknown_chunk_ids = sorted(
        {
            str(chunk_id)
            for item in item_dicts
            if isinstance(item.get("chunk_ids"), list)
            for chunk_id in item["chunk_ids"]
            if not chunk_id or store.get_chunk(str(chunk_id)) is None
        }
    )
    metadata_only_chunk_ids = sorted(
        chunk_id for chunk_id in unknown_chunk_ids if chunk_id in metadata_chunk_ids
    )
    return {
        "present": True,
        "item_count": len(item_dicts),
        "missing_top_level_fields": missing_top_level_fields,
        "missing_item_fields": missing_item_fields,
        "missing_summary_fields": missing_summary_fields,
        "keep_items_without_chunks": keep_items_without_chunks,
        "unknown_chunk_ids": unknown_chunk_ids,
        "metadata_only_chunk_ids": metadata_only_chunk_ids,
        "complete": bool(item_dicts)
        and not missing_top_level_fields
        and not missing_item_fields
        and not missing_summary_fields
        and keep_items_without_chunks == 0
        and not unknown_chunk_ids,
    }


def _trace_entries(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [entry for entry in payload if isinstance(entry, dict)]
    if isinstance(payload, dict) and not payload.get("_invalid_json"):
        return [payload]
    return []


def _claim_support_sets_status(
    *,
    payload: Any,
    store: EvidenceStore,
    citation_trace: dict[str, Any],
) -> dict[str, Any]:
    metadata_chunk_ids = _metadata_chunk_ids(store)
    if payload is None:
        return {
            "present": False,
            "support_set_count": 0,
            "missing_top_level_fields": CLAIM_SUPPORT_SET_TOP_LEVEL_FIELDS,
            "missing_support_set_fields": CLAIM_SUPPORT_SET_REQUIRED_FIELDS,
            "missing_evidence_fields": CLAIM_SUPPORT_EVIDENCE_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_SUPPORT_SET_SUMMARY_FIELDS,
            "support_sets_without_primary": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "citation_support_link_count": 0,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "support_set_count": 0,
            "missing_top_level_fields": CLAIM_SUPPORT_SET_TOP_LEVEL_FIELDS,
            "missing_support_set_fields": CLAIM_SUPPORT_SET_REQUIRED_FIELDS,
            "missing_evidence_fields": CLAIM_SUPPORT_EVIDENCE_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_SUPPORT_SET_SUMMARY_FIELDS,
            "support_sets_without_primary": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "citation_support_link_count": 0,
            "complete": False,
        }
    if not isinstance(payload, dict):
        return {
            "present": True,
            "support_set_count": 0,
            "missing_top_level_fields": CLAIM_SUPPORT_SET_TOP_LEVEL_FIELDS,
            "missing_support_set_fields": CLAIM_SUPPORT_SET_REQUIRED_FIELDS,
            "missing_evidence_fields": CLAIM_SUPPORT_EVIDENCE_REQUIRED_FIELDS,
            "missing_summary_fields": CLAIM_SUPPORT_SET_SUMMARY_FIELDS,
            "support_sets_without_primary": 0,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "citation_support_link_count": 0,
            "complete": False,
        }
    raw_sets = payload.get("support_sets")
    support_sets = raw_sets if isinstance(raw_sets, list) else []
    set_dicts = [item for item in support_sets if isinstance(item, dict)]
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    evidence_items = [
        evidence
        for item in set_dicts
        for key in (
            "primary_evidence",
            "supporting_evidence",
            "context_evidence",
            "structured_evidence",
            "contradicting_evidence",
        )
        for evidence in (item.get(key) if isinstance(item.get(key), list) else [])
        if isinstance(evidence, dict)
    ]
    missing_top_level_fields = [
        field for field in CLAIM_SUPPORT_SET_TOP_LEVEL_FIELDS if field not in payload
    ]
    missing_support_set_fields = sorted(
        {
            field
            for item in set_dicts
            for field in CLAIM_SUPPORT_SET_REQUIRED_FIELDS
            if field not in item
        }
    )
    missing_evidence_fields = sorted(
        {
            field
            for evidence in evidence_items
            for field in CLAIM_SUPPORT_EVIDENCE_REQUIRED_FIELDS
            if field not in evidence
        }
    )
    missing_summary_fields = [
        field for field in CLAIM_SUPPORT_SET_SUMMARY_FIELDS if field not in summary
    ]
    support_sets_without_primary = len(
        [
            item
            for item in set_dicts
            if not isinstance(item.get("primary_evidence"), list)
            or not item.get("primary_evidence")
        ]
    )
    unknown_chunk_ids = sorted(
        {
            str(evidence.get("chunk_id") or "")
            for evidence in evidence_items
            if not evidence.get("chunk_id")
            or store.get_chunk(str(evidence.get("chunk_id"))) is None
        }
    )
    metadata_only_chunk_ids = sorted(
        chunk_id for chunk_id in unknown_chunk_ids if chunk_id in metadata_chunk_ids
    )
    citation_support_link_count = 0
    references = citation_trace.get("references")
    if isinstance(references, list):
        citation_support_link_count = len(
            [
                reference
                for reference in references
                if isinstance(reference, dict)
                and (
                    reference.get("support_set_ids")
                    or reference.get("claim_ids")
                    or reference.get("supporting_chunk_ids")
                )
            ]
        )
    return {
        "present": True,
        "support_set_count": len(set_dicts),
        "missing_top_level_fields": missing_top_level_fields,
        "missing_support_set_fields": missing_support_set_fields,
        "missing_evidence_fields": missing_evidence_fields,
        "missing_summary_fields": missing_summary_fields,
        "support_sets_without_primary": support_sets_without_primary,
        "unknown_chunk_ids": unknown_chunk_ids,
        "metadata_only_chunk_ids": metadata_only_chunk_ids,
        "citation_support_link_count": citation_support_link_count,
        "complete": bool(set_dicts)
        and not missing_top_level_fields
        and not missing_support_set_fields
        and not missing_evidence_fields
        and not missing_summary_fields
        and support_sets_without_primary == 0
        and not unknown_chunk_ids,
    }


def _ingestion_artifact_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "entry_count": 0,
            "success_count": 0,
            "missing_fields": INGESTION_TRACE_REQUIRED_FIELDS,
            "missing_fetch_trace_count": 0,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "entry_count": 0,
            "success_count": 0,
            "missing_fields": INGESTION_TRACE_REQUIRED_FIELDS,
            "missing_fetch_trace_count": 0,
            "complete": False,
        }
    entries = _trace_entries(payload)
    success_entries = [entry for entry in entries if entry.get("status") == "success"]
    missing_fields = sorted(
        {
            field
            for entry in success_entries
            for field in INGESTION_TRACE_REQUIRED_FIELDS
            if field not in entry
        }
    )
    missing_fetch_trace_count = len(
        [
            entry
            for entry in success_entries
            if not isinstance(entry.get("fetch_trace"), dict)
            or "cache_hit" not in entry["fetch_trace"]
        ]
    )
    missing_chunk_ids_count = len(
        [
            entry
            for entry in success_entries
            if not isinstance(entry.get("chunk_ids"), list) or not entry["chunk_ids"]
        ]
    )
    return {
        "present": True,
        "entry_count": len(entries),
        "success_count": len(success_entries),
        "missing_fields": missing_fields,
        "missing_fetch_trace_count": missing_fetch_trace_count,
        "missing_chunk_ids_count": missing_chunk_ids_count,
        "complete": bool(success_entries)
        and not missing_fields
        and missing_fetch_trace_count == 0
        and missing_chunk_ids_count == 0,
    }


def _chunk_quality_artifact_status(
    *,
    payload: Any,
    store: EvidenceStore,
) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "entry_count": 0,
            "missing_fields": CHUNK_QUALITY_TRACE_REQUIRED_FIELDS,
            "missing_quality_fields": CHUNK_QUALITY_REQUIRED_FIELDS,
            "invalid_quality_value_count": 0,
            "unknown_chunk_ids": [],
            "invalid_token_count": 0,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "entry_count": 0,
            "missing_fields": CHUNK_QUALITY_TRACE_REQUIRED_FIELDS,
            "missing_quality_fields": CHUNK_QUALITY_REQUIRED_FIELDS,
            "invalid_quality_value_count": 0,
            "unknown_chunk_ids": [],
            "invalid_token_count": 0,
            "complete": False,
        }
    entries = _trace_entries(payload)
    missing_fields = sorted(
        {
            field
            for entry in entries
            for field in CHUNK_QUALITY_TRACE_REQUIRED_FIELDS
            if field not in entry
        }
    )
    unknown_chunk_ids = sorted(
        {
            str(entry.get("chunk_id") or "")
            for entry in entries
            if not entry.get("chunk_id") or store.get_chunk(str(entry.get("chunk_id"))) is None
        }
    )
    invalid_token_count = len(
        [entry for entry in entries if _coerce_int(entry.get("token_count")) <= 0]
    )
    missing_quality_fields = sorted(
        {
            field
            for entry in entries
            for field in CHUNK_QUALITY_REQUIRED_FIELDS
            if not isinstance(entry.get("quality"), dict)
            or field not in entry["quality"]
        }
    )
    invalid_quality_value_count = len(
        [
            entry
            for entry in entries
            if not _quality_values_are_valid(entry.get("quality"))
        ]
    )
    return {
        "present": True,
        "entry_count": len(entries),
        "missing_fields": missing_fields,
        "missing_quality_fields": missing_quality_fields,
        "invalid_quality_value_count": invalid_quality_value_count,
        "unknown_chunk_ids": unknown_chunk_ids,
        "invalid_token_count": invalid_token_count,
        "complete": bool(entries)
        and not missing_fields
        and not missing_quality_fields
        and not unknown_chunk_ids
        and invalid_token_count == 0
        and invalid_quality_value_count == 0,
    }


def _coverage_evidence_pack_status(
    *,
    payload: Any,
    store: EvidenceStore,
) -> dict[str, Any]:
    evidence_by_id = _evidence_rows_by_display_id(store)
    metadata_chunk_ids = _metadata_chunk_ids(store)
    if payload is None:
        return {
            "present": False,
            "pack_count": 0,
            "evidence_count": 0,
            "missing_pack_fields": COVERAGE_EVIDENCE_PACK_REQUIRED_FIELDS,
            "missing_evidence_fields": COVERAGE_EVIDENCE_REQUIRED_FIELDS,
            "missing_evidence_coverage_fields": COVERAGE_EVIDENCE_COVERAGE_FIELDS,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "evidence_id_resolved_count": 0,
            "non_traceable_evidence_count": 0,
            "evidence_without_supported_claims": 0,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "pack_count": 0,
            "evidence_count": 0,
            "missing_pack_fields": COVERAGE_EVIDENCE_PACK_REQUIRED_FIELDS,
            "missing_evidence_fields": COVERAGE_EVIDENCE_REQUIRED_FIELDS,
            "missing_evidence_coverage_fields": COVERAGE_EVIDENCE_COVERAGE_FIELDS,
            "unknown_chunk_ids": [],
            "metadata_only_chunk_ids": [],
            "evidence_id_resolved_count": 0,
            "non_traceable_evidence_count": 0,
            "evidence_without_supported_claims": 0,
            "complete": False,
        }
    packs = payload if isinstance(payload, list) else []
    pack_dicts = [pack for pack in packs if isinstance(pack, dict)]
    evidence_items = [
        evidence
        for pack in pack_dicts
        for evidence in (
            pack.get("top_evidence") if isinstance(pack.get("top_evidence"), list) else []
        )
        if isinstance(evidence, dict)
    ]
    missing_pack_fields = sorted(
        {
            field
            for pack in pack_dicts
            for field in COVERAGE_EVIDENCE_PACK_REQUIRED_FIELDS
            if field not in pack
        }
    )
    missing_evidence_fields = sorted(
        {
            field
            for evidence in evidence_items
            for field in COVERAGE_EVIDENCE_REQUIRED_FIELDS
            if field not in evidence
        }
    )
    missing_evidence_coverage_fields = sorted(
        {
            field
            for pack in pack_dicts
            for field in COVERAGE_EVIDENCE_COVERAGE_FIELDS
            if not isinstance(pack.get("evidence_coverage"), dict)
            or field not in pack["evidence_coverage"]
        }
    )
    unknown_chunk_ids = sorted(
        {
            str(evidence.get("chunk_id") or "")
            for evidence in evidence_items
            if evidence.get("chunk_id")
            and store.get_chunk(str(evidence.get("chunk_id"))) is None
        }
    )
    metadata_only_chunk_ids = sorted(
        chunk_id for chunk_id in unknown_chunk_ids if chunk_id in metadata_chunk_ids
    )
    evidence_id_resolved_count = len(
        [
            evidence
            for evidence in evidence_items
            if str(evidence.get("evidence_id") or "") in evidence_by_id
        ]
    )
    non_traceable_evidence_count = len(
        [
            evidence
            for evidence in evidence_items
            if not evidence.get("chunk_id")
            and not isinstance(evidence.get("citation_anchor"), dict)
        ]
    )
    evidence_without_supported_claims = len(
        [
            evidence
            for evidence in evidence_items
            if not isinstance(evidence.get("supported_claims"), list)
            or not evidence.get("supported_claims")
        ]
    )
    coverage_without_claim_support = len(
        [
            pack
            for pack in pack_dicts
            if not isinstance(pack.get("evidence_coverage"), dict)
            or not pack["evidence_coverage"].get("has_claim_support")
        ]
    )
    schema_complete = (
        bool(pack_dicts)
        and not missing_pack_fields
        and not missing_evidence_fields
        and not missing_evidence_coverage_fields
    )
    traceability_complete = (
        bool(evidence_items)
        and not unknown_chunk_ids
        and non_traceable_evidence_count == 0
    )
    claim_binding_complete = bool(evidence_items) and evidence_without_supported_claims == 0
    return {
        "present": True,
        "pack_count": len(pack_dicts),
        "evidence_count": len(evidence_items),
        "missing_pack_fields": missing_pack_fields,
        "missing_evidence_fields": missing_evidence_fields,
        "missing_evidence_coverage_fields": missing_evidence_coverage_fields,
        "unknown_chunk_ids": unknown_chunk_ids,
        "metadata_only_chunk_ids": metadata_only_chunk_ids,
        "evidence_id_resolved_count": evidence_id_resolved_count,
        "non_traceable_evidence_count": non_traceable_evidence_count,
        "evidence_without_supported_claims": evidence_without_supported_claims,
        "coverage_without_claim_support": coverage_without_claim_support,
        "schema_complete": schema_complete,
        "traceability_complete": traceability_complete,
        "claim_binding_complete": claim_binding_complete,
        "complete": schema_complete
        and traceability_complete
        and claim_binding_complete,
    }


def _coverage_evidence_pack_complete_for_level(
    status: dict[str, Any],
    verified_requirement_level: str,
) -> bool:
    if verified_requirement_level in {"lite", "standard"}:
        return bool(
            status.get("schema_complete")
            and status.get("traceability_complete")
        )
    return bool(status.get("complete"))


def _quality_values_are_valid(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if any(
        not isinstance(value.get(field), int | float)
        for field in CHUNK_QUALITY_NUMERIC_FIELDS
    ):
        return False
    return isinstance(value.get("low_content"), bool)


def _task_evidence_trace_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "entry_count": 0,
            "missing_fields": TASK_EVIDENCE_TRACE_REQUIRED_FIELDS,
            "empty_query_count": 0,
            "invalid_count_fields": [],
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "entry_count": 0,
            "missing_fields": TASK_EVIDENCE_TRACE_REQUIRED_FIELDS,
            "empty_query_count": 0,
            "invalid_count_fields": [],
            "complete": False,
        }
    entries = _trace_entries(payload)
    missing_fields = sorted(
        {
            field
            for entry in entries
            for field in TASK_EVIDENCE_TRACE_REQUIRED_FIELDS
            if field not in entry
        }
    )
    empty_query_count = len(
        [
            entry
            for entry in entries
            if not isinstance(entry.get("queries"), list) or not entry["queries"]
        ]
    )
    count_fields = [
        "retrieved_chunk_count",
        "eligible_chunk_count",
        "writer_selected_chunk_count",
        "cited_chunk_count",
        "claim_bound_chunk_count",
    ]
    invalid_count_fields = sorted(
        {
            f"{entry.get('task_id') or '<missing>'}:{field}"
            for entry in entries
            for field in count_fields
            if field in entry and _coerce_int(entry.get(field)) < 0
        }
    )
    return {
        "present": True,
        "entry_count": len(entries),
        "missing_fields": missing_fields,
        "empty_query_count": empty_query_count,
        "invalid_count_fields": invalid_count_fields,
        "complete": bool(entries)
        and not missing_fields
        and empty_query_count == 0
        and not invalid_count_fields,
    }


def _active_search_trace_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "missing_fields": ACTIVE_SEARCH_TRACE_REQUIRED_FIELDS,
            "record_count": 0,
            "missing_record_fields": [],
            "missing_budget_stop_reason": True,
            "searched_without_records": False,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "missing_fields": ACTIVE_SEARCH_TRACE_REQUIRED_FIELDS,
            "record_count": 0,
            "missing_record_fields": [],
            "missing_budget_stop_reason": True,
            "searched_without_records": False,
            "complete": False,
        }
    if not isinstance(payload, dict):
        return {
            "present": True,
            "invalid_type": type(payload).__name__,
            "missing_fields": ACTIVE_SEARCH_TRACE_REQUIRED_FIELDS,
            "record_count": 0,
            "missing_record_fields": [],
            "missing_budget_stop_reason": True,
            "searched_without_records": False,
            "complete": False,
        }
    missing_fields = [
        field for field in ACTIVE_SEARCH_TRACE_REQUIRED_FIELDS if field not in payload
    ]
    records = payload.get("records")
    record_items = records if isinstance(records, list) else []
    missing_record_fields = sorted(
        {
            f"{record.get('claim_id') or index}:{field}"
            for index, record in enumerate(record_items)
            if isinstance(record, dict)
            for field in ACTIVE_SEARCH_RECORD_REQUIRED_FIELDS
            if field not in record
        }
    )
    non_object_records = len(
        [record for record in record_items if not isinstance(record, dict)]
    )
    budget = payload.get("budget")
    missing_budget_stop_reason = (
        not isinstance(budget, dict) or "stop_reason" not in budget
    )
    searched_claims = _coerce_int(payload.get("searched_claims"))
    searched_without_records = searched_claims > 0 and not record_items
    return {
        "present": True,
        "enabled": payload.get("enabled"),
        "searched_claims": searched_claims,
        "record_count": len(record_items),
        "missing_fields": missing_fields,
        "missing_record_fields": missing_record_fields,
        "non_object_record_count": non_object_records,
        "missing_budget_stop_reason": missing_budget_stop_reason,
        "searched_without_records": searched_without_records,
        "complete": not missing_fields
        and non_object_records == 0
        and not missing_record_fields
        and not missing_budget_stop_reason
        and not searched_without_records,
    }


def _iterative_retrieval_trace_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "missing_fields": ITERATIVE_RETRIEVAL_TRACE_REQUIRED_FIELDS,
            "round_count": 0,
            "missing_round_fields": [],
            "missing_claim_record_fields": [],
            "round_count_mismatch": False,
            "searched_without_rounds": False,
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "missing_fields": ITERATIVE_RETRIEVAL_TRACE_REQUIRED_FIELDS,
            "round_count": 0,
            "missing_round_fields": [],
            "missing_claim_record_fields": [],
            "round_count_mismatch": False,
            "searched_without_rounds": False,
            "complete": False,
        }
    if not isinstance(payload, dict):
        return {
            "present": True,
            "invalid_type": type(payload).__name__,
            "missing_fields": ITERATIVE_RETRIEVAL_TRACE_REQUIRED_FIELDS,
            "round_count": 0,
            "missing_round_fields": [],
            "missing_claim_record_fields": [],
            "round_count_mismatch": False,
            "searched_without_rounds": False,
            "complete": False,
        }
    missing_fields = [
        field
        for field in ITERATIVE_RETRIEVAL_TRACE_REQUIRED_FIELDS
        if field not in payload
    ]
    rounds = payload.get("rounds")
    round_items = rounds if isinstance(rounds, list) else []
    missing_round_fields = sorted(
        {
            f"{round_payload.get('round_index') or index}:{field}"
            for index, round_payload in enumerate(round_items)
            if isinstance(round_payload, dict)
            for field in ITERATIVE_RETRIEVAL_ROUND_REQUIRED_FIELDS
            if field not in round_payload
        }
    )
    missing_claim_record_fields = sorted(
        {
            (
                f"{round_payload.get('round_index') or round_index}:"
                f"{claim_record.get('claim_id') or claim_index}:{field}"
            )
            for round_index, round_payload in enumerate(round_items)
            if isinstance(round_payload, dict)
            for claim_index, claim_record in enumerate(
                round_payload.get("claim_records")
                if isinstance(round_payload.get("claim_records"), list)
                else []
            )
            if isinstance(claim_record, dict)
            for field in ITERATIVE_RETRIEVAL_CLAIM_REQUIRED_FIELDS
            if field not in claim_record
        }
    )
    non_object_rounds = len(
        [round_payload for round_payload in round_items if not isinstance(round_payload, dict)]
    )
    non_object_claim_records = sum(
        len(
            [
                claim_record
                for claim_record in round_payload.get("claim_records", [])
                if not isinstance(claim_record, dict)
            ]
        )
        for round_payload in round_items
        if isinstance(round_payload, dict)
        and isinstance(round_payload.get("claim_records"), list)
    )
    total_rounds = _coerce_int(payload.get("total_rounds"))
    total_searched_claims = _coerce_int(payload.get("total_searched_claims"))
    round_count_mismatch = total_rounds != len(round_items)
    searched_without_rounds = total_searched_claims > 0 and not round_items
    return {
        "present": True,
        "enabled": payload.get("enabled"),
        "total_rounds": total_rounds,
        "total_searched_claims": total_searched_claims,
        "round_count": len(round_items),
        "missing_fields": missing_fields,
        "missing_round_fields": missing_round_fields,
        "missing_claim_record_fields": missing_claim_record_fields,
        "non_object_round_count": non_object_rounds,
        "non_object_claim_record_count": non_object_claim_records,
        "round_count_mismatch": round_count_mismatch,
        "searched_without_rounds": searched_without_rounds,
        "complete": not missing_fields
        and non_object_rounds == 0
        and non_object_claim_records == 0
        and not missing_round_fields
        and not missing_claim_record_fields
        and not round_count_mismatch
        and not searched_without_rounds,
    }


def _compression_artifact_status(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {
            "present": False,
            "chunk_funnel_count": 0,
            "missing_stages": COMPRESSION_FUNNEL_STAGES,
            "missing_stage_details": [],
            "complete": False,
        }
    if isinstance(payload, dict) and payload.get("_invalid_json"):
        return {
            "present": True,
            "invalid_json": True,
            "chunk_funnel_count": 0,
            "missing_stages": COMPRESSION_FUNNEL_STAGES,
            "missing_stage_details": [],
            "complete": False,
        }
    entries = payload if isinstance(payload, list) else [payload]
    chunk_funnels: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        funnel = entry.get("compression_funnel_trace")
        if isinstance(funnel, dict):
            chunk_funnels.append(funnel)
            continue
        if all(stage in entry for stage in COMPRESSION_FUNNEL_STAGES):
            chunk_funnels.append(entry)
    missing_stages = COMPRESSION_FUNNEL_STAGES
    if chunk_funnels:
        stage_sets = [set(funnel) for funnel in chunk_funnels]
        best_stage_set = max(stage_sets, key=len)
        missing_stages = [
            stage for stage in COMPRESSION_FUNNEL_STAGES if stage not in best_stage_set
        ]
    missing_stage_details = _compression_stage_detail_issues(chunk_funnels)
    return {
        "present": True,
        "chunk_funnel_count": len(chunk_funnels),
        "missing_stages": missing_stages,
        "missing_stage_details": missing_stage_details,
        "complete": bool(chunk_funnels)
        and not missing_stages
        and not missing_stage_details,
    }


def _compression_stage_detail_issues(
    chunk_funnels: list[dict[str, Any]],
) -> list[str]:
    issues: list[str] = []
    for index, funnel in enumerate(chunk_funnels):
        for stage in COMPRESSION_FUNNEL_STAGES:
            stage_payload = funnel.get(stage)
            if not isinstance(stage_payload, dict):
                issues.append(f"{index}:{stage}:missing_payload")
                continue
            if "count" not in stage_payload:
                issues.append(f"{index}:{stage}:missing_count")
            elif _coerce_int(stage_payload.get("count")) < 0:
                issues.append(f"{index}:{stage}:invalid_count")
            if not isinstance(stage_payload.get("chunk_ids"), list):
                issues.append(f"{index}:{stage}:missing_chunk_ids")
            if stage in COMPRESSION_DROP_STAGES:
                dropped = stage_payload.get("dropped")
                if not isinstance(dropped, list):
                    issues.append(f"{index}:{stage}:missing_dropped")
                    continue
                for dropped_index, dropped_item in enumerate(dropped):
                    if not isinstance(dropped_item, dict) or not dropped_item.get("reason"):
                        issues.append(
                            f"{index}:{stage}:dropped:{dropped_index}:missing_reason"
                        )
    return issues


def _has_query_constraint_trace(event: dict[str, Any]) -> bool:
    return _query_constraint_trace(event) is not None


def _query_constraint_trace(event: dict[str, Any]) -> dict[str, Any] | None:
    metadata = event.get("metadata")
    if not isinstance(metadata, dict):
        return None
    if isinstance(metadata.get("query_constraint_trace"), dict):
        return metadata["query_constraint_trace"]
    retrieval_trace = metadata.get("retrieval_trace")
    if isinstance(retrieval_trace, dict) and isinstance(
        retrieval_trace.get("query_constraint_trace"), dict
    ):
        return retrieval_trace["query_constraint_trace"]
    return None


def _provider_attempts_from_routing(provider_routing: dict[str, Any]) -> list[Any]:
    provider_attempts = provider_routing.get("provider_attempts")
    if isinstance(provider_attempts, list) and provider_attempts:
        return provider_attempts
    retrieval_broker_trace = provider_routing.get("retrieval_broker_trace")
    if not isinstance(retrieval_broker_trace, dict):
        return []
    attempts_by_family = retrieval_broker_trace.get("provider_attempts_by_family")
    if not isinstance(attempts_by_family, dict):
        return []
    flattened: list[Any] = []
    for family_attempts in attempts_by_family.values():
        if isinstance(family_attempts, list):
            flattened.extend(family_attempts)
    return flattened


def _attempted_providers_from_routing(provider_routing: dict[str, Any]) -> list[str]:
    attempted_providers = provider_routing.get("attempted_providers")
    if isinstance(attempted_providers, list) and attempted_providers:
        return [str(provider) for provider in attempted_providers if provider]
    return [
        str(attempt.get("provider"))
        for attempt in _provider_attempts_from_routing(provider_routing)
        if isinstance(attempt, dict) and attempt.get("provider")
    ]


def _query_constraint_trace_issues(event: dict[str, Any]) -> list[str]:
    trace = _query_constraint_trace(event)
    event_id = str(event.get("event_id") or "")
    if trace is None:
        return [f"{event_id}:missing_query_constraint_trace"]

    issues: list[str] = []
    constraints = trace.get("constraints")
    if not isinstance(constraints, dict):
        issues.append(f"{event_id}:missing_constraints")
    else:
        filtered_count = _coerce_int(
            constraints.get("source_constraint_filtered_count")
        )
        if constraints.get("source_constraint_filter_applied") and filtered_count > 0:
            rejected_candidates = constraints.get("source_constraint_rejected_candidates")
            if not isinstance(rejected_candidates, list) or len(rejected_candidates) < filtered_count:
                issues.append(f"{event_id}:missing_rejected_candidates")
            else:
                for candidate_index, candidate in enumerate(rejected_candidates):
                    if not isinstance(candidate, dict):
                        issues.append(
                            f"{event_id}:rejected_candidate:{candidate_index}:invalid"
                        )
                        continue
                    if not candidate.get("rejection_reason"):
                        issues.append(
                            f"{event_id}:rejected_candidate:{candidate_index}:missing_reason"
                        )
                    if not candidate.get("source_family"):
                        issues.append(
                            f"{event_id}:rejected_candidate:{candidate_index}:missing_source_family"
                        )
    if not trace.get("query"):
        issues.append(f"{event_id}:missing_query")
    if not isinstance(trace.get("selected_providers"), list):
        issues.append(f"{event_id}:missing_selected_providers")
    if not isinstance(trace.get("actual_source_families"), list):
        issues.append(f"{event_id}:missing_actual_source_families")

    provider_routing = trace.get("provider_routing")
    if not isinstance(provider_routing, dict):
        issues.append(f"{event_id}:missing_provider_routing")
        return issues

    provider = str(event.get("provider") or "")
    if provider == "fulltext_ingestion":
        attempted_providers = _attempted_providers_from_routing(provider_routing)
        provider_attempts = _provider_attempts_from_routing(provider_routing)
        if not attempted_providers:
            issues.append(f"{event_id}:missing_attempted_providers")
        if not provider_attempts:
            issues.append(f"{event_id}:missing_provider_attempts")
        else:
            for attempt_index, attempt in enumerate(provider_attempts):
                if not isinstance(attempt, dict):
                    issues.append(f"{event_id}:provider_attempt:{attempt_index}:invalid")
                    continue
                if not attempt.get("provider"):
                    issues.append(
                        f"{event_id}:provider_attempt:{attempt_index}:missing_provider"
                    )
                if not attempt.get("status"):
                    issues.append(
                        f"{event_id}:provider_attempt:{attempt_index}:missing_status"
                    )
    return issues


def _retrieval_event_trace_status(events: list[dict[str, Any]]) -> dict[str, Any]:
    missing_event_ids = [
        str(event.get("event_id") or "")
        for event in events
        if not _has_query_constraint_trace(event)
    ]
    structure_issues = [
        issue
        for event in events
        for issue in _query_constraint_trace_issues(event)
        if not issue.endswith(":missing_query_constraint_trace")
    ]
    return {
        "event_count": len(events),
        "missing_query_constraint_trace_count": len(missing_event_ids),
        "missing_event_ids": missing_event_ids,
        "structure_issues": structure_issues,
        "complete": not missing_event_ids and not structure_issues,
    }


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    db_path = Path(args.db)
    trace_dir = Path(args.trace_dir) if args.trace_dir else None
    store = EvidenceStore(str(db_path))
    trace = store.export_rag_trace(args.run_id)
    counts = trace["counts"]
    retrieval_events = trace.get("retrieval_events") or []
    claim_supports = store.get_claim_supports_for_run(args.run_id)
    final_report = _load_final_report(args)
    artifact_status = _artifact_status(trace_dir)
    trace_payloads = _load_trace_payloads(trace_dir)
    rag_metrics = trace_payloads.get("rag_metrics")
    if not isinstance(rag_metrics, dict):
        rag_metrics = {}
    red_blue_audit = trace_payloads.get("red_blue_audit")
    if not isinstance(red_blue_audit, dict):
        red_blue_audit = {}
    audit_summary = red_blue_audit.get("summary")
    if not isinstance(audit_summary, dict):
        audit_summary = {}
    run_manifest = trace_payloads.get("run_manifest")
    if not isinstance(run_manifest, dict):
        run_manifest = {}
    citation_trace = _load_citation_trace(trace_dir)
    citation_marker_count, valid_citation_marker_count = _citation_counts(
        store=store,
        final_report=final_report,
        citation_trace=citation_trace,
    )
    rag_metric_status = _metric_group_status(
        payload=rag_metrics,
        groups=RAG_METRIC_FIELD_GROUPS,
    )
    audit_metric_status = _metric_group_status(
        payload=audit_summary,
        groups=AUDIT_SUMMARY_FIELD_GROUPS,
    )
    citation_trace_status = _metric_group_status(
        payload=citation_trace,
        groups={"citation_trace": CITATION_TRACE_FIELDS},
    )
    citation_invalid_reason_status = _citation_invalid_reason_status(citation_trace)
    claim_outline_artifact_status = _claim_outline_artifact_status(
        payload=trace_payloads.get("claim_evidence_outline"),
        store=store,
    )
    claim_support_sets_status = _claim_support_sets_status(
        payload=trace_payloads.get("claim_support_sets"),
        store=store,
        citation_trace=citation_trace,
    )
    ingestion_artifact_status = _ingestion_artifact_status(
        trace_payloads.get("ingestion_trace")
    )
    chunk_quality_artifact_status = _chunk_quality_artifact_status(
        payload=trace_payloads.get("chunk_quality_trace"),
        store=store,
    )
    coverage_evidence_pack_status = _coverage_evidence_pack_status(
        payload=trace_payloads.get("coverage_evidence_pack"),
        store=store,
    )
    binding_artifact_status = _binding_artifact_status(
        trace_payloads.get("claim_evidence_bindings")
    )
    revision_action_status = _revision_action_status(
        trace_payloads.get("revision_actions")
    )
    claim_support_trace_status = _claim_support_trace_status(claim_supports)
    compression_artifact_status = _compression_artifact_status(
        trace_payloads.get("compression_trace")
    )
    task_evidence_metrics = trace_payloads.get("task_evidence_metrics")
    if not isinstance(task_evidence_metrics, dict):
        task_evidence_metrics = {}
    task_evidence_trace_status = _task_evidence_trace_status(
        trace_payloads.get("task_evidence_trace")
    )
    task_evidence_metric_status = _metric_group_status(
        payload=task_evidence_metrics,
        groups={"task_evidence": TASK_EVIDENCE_METRIC_FIELDS},
    )
    active_search_trace_status = _active_search_trace_status(
        trace_payloads.get("active_search_trace")
    )
    iterative_retrieval_trace_status = _iterative_retrieval_trace_status(
        trace_payloads.get("iterative_retrieval_trace")
    )
    retrieval_event_trace_status = _retrieval_event_trace_status(retrieval_events)
    verified_profile = _is_verified_profile(rag_metrics, run_manifest)
    verified_requirement_level = _verified_requirement_level(rag_metrics, run_manifest)
    verified_profile_config_status = _verified_profile_config_status(run_manifest)

    summary: dict[str, Any] = {
        "run_id": args.run_id,
        "db": str(db_path),
        "rag_profile": rag_metrics.get("rag_profile") or run_manifest.get("rag_profile"),
        "verified_profile": verified_profile,
        "verified_requirement_level": verified_requirement_level,
        "documents": int(counts["documents"]),
        "evidence_chunks": int(counts["chunks"]),
        "retrieval_events": int(counts["retrieval_events"]),
        "chunk_scores": int(counts["chunk_scores"]),
        "writer_selected_chunk_count": int(counts["writer_selected_chunks"]),
        "writer_selected_evidence_count": _selected_evidence_count(store),
        "citation_marker_count": citation_marker_count,
        "valid_citation_marker_count": valid_citation_marker_count,
        "claims": int(counts["claims"]),
        "claim_support": int(counts["claim_supports"]),
        "artifact_status": artifact_status,
        "metric_status": {
            "rag_metrics": rag_metric_status,
            "red_blue_audit_summary": audit_metric_status,
            "citation_render_trace": citation_trace_status,
            "citation_invalid_reasons": citation_invalid_reason_status,
            "claim_evidence_outline": claim_outline_artifact_status,
            "claim_support_sets": claim_support_sets_status,
            "ingestion_trace": ingestion_artifact_status,
            "chunk_quality_trace": chunk_quality_artifact_status,
            "coverage_evidence_pack": coverage_evidence_pack_status,
            "claim_evidence_bindings": binding_artifact_status,
            "revision_actions": revision_action_status,
            "claim_support_trace": claim_support_trace_status,
            "compression_trace": compression_artifact_status,
            "task_evidence_trace": task_evidence_trace_status,
            "task_evidence_metrics": task_evidence_metric_status,
            "active_search_trace": active_search_trace_status,
            "iterative_retrieval_trace": iterative_retrieval_trace_status,
            "retrieval_events": retrieval_event_trace_status,
            "verified_profile_config": verified_profile_config_status,
        },
    }
    missing = _missing_counts(summary)
    warnings: list[str] = []
    if citation_marker_count <= 0:
        missing.append("citation_marker_count")
    if valid_citation_marker_count <= 0:
        missing.append("valid_citation_marker_count")
    if trace_dir is not None:
        required_artifacts = set(
            _required_trace_artifacts_for_level(verified_requirement_level)
        )
        missing_artifacts = [
            f"artifact:{name}"
            for name, exists in artifact_status.items()
            if not exists
            and (not verified_profile or name in required_artifacts)
        ]
        if verified_profile:
            missing.extend(missing_artifacts)
        else:
            warnings.extend(missing_artifacts)
    if rag_metrics:
        missing.extend(
            _missing_from_group_status(
                prefix="rag_metrics",
                group_status=rag_metric_status,
            )
            if verified_profile
            else []
        )
        warnings.extend(
            _missing_from_group_status(
                prefix="rag_metrics",
                group_status=rag_metric_status,
            )
            if not verified_profile
            else []
        )
        warnings.extend(_citation_consistency_warnings(rag_metrics))
    if red_blue_audit:
        missing.extend(
            _missing_from_group_status(
                prefix="red_blue_audit.summary",
                group_status=audit_metric_status,
            )
            if verified_profile
            else []
        )
        warnings.extend(
            _missing_from_group_status(
                prefix="red_blue_audit.summary",
                group_status=audit_metric_status,
            )
            if not verified_profile
            else []
        )
    if citation_trace:
        missing.extend(
            _missing_from_group_status(
                prefix="citation_render_trace",
                group_status=citation_trace_status,
            )
            if verified_profile
            else []
        )
        warnings.extend(
            _missing_from_group_status(
                prefix="citation_render_trace",
                group_status=citation_trace_status,
            )
            if not verified_profile
            else []
        )
        warnings.extend(_citation_consistency_warnings(citation_trace))
    if citation_trace and not citation_invalid_reason_status.get("complete"):
        warning = "citation_invalid_markers_missing_reason"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not claim_outline_artifact_status.get("complete"):
        warning = "claim_evidence_outline_missing_valid_claim_items"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not claim_support_sets_status.get("complete"):
        warning = "claim_support_sets_missing_valid_primary_support_sets"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if (
        trace_dir is not None
        and claim_support_sets_status.get("present")
        and citation_trace
        and claim_support_sets_status.get("citation_support_link_count", 0) <= 0
    ):
        warning = "citation_trace_missing_claim_support_set_links"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not ingestion_artifact_status.get("complete"):
        warning = "ingestion_trace_missing_successful_fetch_trace"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not chunk_quality_artifact_status.get("complete"):
        warning = "chunk_quality_trace_missing_valid_chunk_quality_rows"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    coverage_pack_complete_for_level = _coverage_evidence_pack_complete_for_level(
        coverage_evidence_pack_status,
        verified_requirement_level,
    )
    if trace_dir is not None and not coverage_pack_complete_for_level:
        warning = "coverage_evidence_pack_missing_traceable_supported_evidence"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    elif (
        verified_profile
        and verified_requirement_level in {"lite", "standard"}
        and not coverage_evidence_pack_status.get("claim_binding_complete")
    ):
        warnings.append("coverage_evidence_pack_claim_binding_incomplete")
    if binding_artifact_status.get("present") and not binding_artifact_status.get("complete"):
        warning = "claim_evidence_bindings_missing_binding_method_or_empty"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if revision_action_status.get("present") and not revision_action_status.get("complete"):
        warning = "revision_actions_missing_valid_v3_required_action"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if not claim_support_trace_status.get("complete"):
        warning = "claim_support_trace_missing_binding_or_repair_fields"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not compression_artifact_status.get("complete"):
        warning = (
            "compression_trace_missing_stage_details"
            if compression_artifact_status.get("missing_stage_details")
            else "compression_trace_missing_chunk_funnel"
        )
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not task_evidence_trace_status.get("complete"):
        warning = "task_evidence_trace_missing_valid_task_rows"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not active_search_trace_status.get("complete"):
        warning = "active_search_trace_missing_valid_repair_rows"
        if _requires_verified_level(verified_requirement_level, "standard"):
            missing.append(warning)
        else:
            warnings.append(warning)
    if trace_dir is not None and not iterative_retrieval_trace_status.get("complete"):
        warning = "iterative_retrieval_trace_missing_valid_rounds"
        if _requires_verified_level(verified_requirement_level, "full"):
            missing.append(warning)
        else:
            warnings.append(warning)
    missing.extend(
        _missing_from_group_status(
            prefix="task_evidence_metrics",
            group_status=task_evidence_metric_status,
        )
        if verified_profile
        else []
    )
    warnings.extend(
        _missing_from_group_status(
            prefix="task_evidence_metrics",
            group_status=task_evidence_metric_status,
        )
        if not verified_profile
        else []
    )
    if retrieval_event_trace_status.get("missing_query_constraint_trace_count"):
        warning = "retrieval_events_missing_query_constraint_trace"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if retrieval_event_trace_status.get("structure_issues"):
        warning = "retrieval_events_missing_provider_routing_trace"
        if verified_profile:
            missing.append(warning)
        else:
            warnings.append(warning)
    if verified_profile and not verified_profile_config_status.get("complete"):
        missing.append("verified_profile_config_incomplete")
    summary["missing"] = missing
    summary["warnings"] = sorted(set(warnings))
    summary["is_valid_verified_trace"] = not missing
    return summary


def main() -> None:
    args = parse_args()
    summary = build_summary(args)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    if args.strict and not summary["is_valid_verified_trace"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
