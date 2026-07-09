"""Shared AgentX verified-profile contract matrix."""

from __future__ import annotations

from typing import Any

VERIFIED_PROFILE = "dag_fulltext_claim_bound_verified"

VERIFIED_MODE_ORDER = {
    "none": 0,
    "lite": 1,
    "standard": 2,
    "full": 3,
}

APP_CONTRACT_DEEP_REQUIRED = (
    "canonical_effective_config.json",
    "resolved_model_matrix.json",
    "run_manifest.json",
    "coverage_trace.json",
    "retrieval_trace.json",
    "source_routing_trace.json",
    "claim_evidence_outline.json",
    "claim_support_sets.json",
    "citation_render_trace.json",
)

APP_CONTRACT_LITE_REQUIRED = (
    "red_blue_audit.json",
    "claim_evidence_bindings.json",
)

APP_CONTRACT_STANDARD_REQUIRED = ("active_search_trace.json",)

APP_CONTRACT_FULL_REQUIRED = ("iterative_retrieval_trace.json",)

CHECKER_TRACE_ARTIFACTS = [
    "rag_metrics.json",
    "ingestion_trace.json",
    "chunk_quality_trace.json",
    "compression_trace.json",
    "coverage_evidence_pack.json",
    "claim_evidence_outline.json",
    "claim_support_sets.json",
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

MODE_GATED_TRACE_ARTIFACTS = {
    "active_search_trace.json": "standard",
    "iterative_retrieval_trace.json": "full",
}


def normalize_verified_mode(value: str | None) -> str:
    normalized = (value or "").strip().lower().replace("-", "_")
    if normalized in {"verified_lite", "red_blue_lite", "deterministic_lite"}:
        return "lite"
    if normalized in {"verified", "verified_standard", "red_blue_standard"}:
        return "standard"
    if normalized in {"verified_full", "red_blue_full"}:
        return "full"
    if normalized in VERIFIED_MODE_ORDER:
        return normalized
    return ""


def requires_verified_level(actual_level: str, required_level: str) -> bool:
    return VERIFIED_MODE_ORDER.get(actual_level, 0) >= VERIFIED_MODE_ORDER[required_level]


def infer_verified_requirement_level(
    *,
    depth: str | None = None,
    rag_profile: str | None = None,
    red_blue_mode: str | None = None,
    red_blue_enabled: bool | None = None,
    active_search_enabled: bool | None = None,
    iterative_retrieval_enabled: bool | None = None,
) -> str:
    """Infer the verification artifact level from config fields."""
    mode = normalize_verified_mode(red_blue_mode)
    if mode and mode != "none":
        return mode

    depth_mode = normalize_verified_mode(depth)
    if depth_mode and depth_mode != "none":
        return depth_mode

    if _optional_bool(iterative_retrieval_enabled):
        return "full"
    if _optional_bool(active_search_enabled):
        return "standard"

    profile_is_verified = (rag_profile or "").strip() == VERIFIED_PROFILE
    if profile_is_verified or _optional_bool(red_blue_enabled):
        return "lite"
    return "none"


def is_verified_profile_config(config: dict[str, Any]) -> bool:
    return (
        str(config.get("rag_profile") or "").strip() == VERIFIED_PROFILE
        or infer_verified_requirement_level(
            depth=str(config.get("depth") or ""),
            rag_profile=str(config.get("rag_profile") or ""),
            red_blue_mode=str(config.get("red_blue_mode") or ""),
            red_blue_enabled=_optional_bool(config.get("red_blue_enabled")),
            active_search_enabled=_optional_bool(
                config.get("red_blue_enable_active_search")
            ),
            iterative_retrieval_enabled=_optional_bool(
                config.get("red_blue_enable_iterative_retrieval")
            ),
        )
        != "none"
    )


def required_app_contract_artifacts(level: str) -> list[str]:
    required = list(APP_CONTRACT_DEEP_REQUIRED)
    if requires_verified_level(level, "lite"):
        required.extend(APP_CONTRACT_LITE_REQUIRED)
    if requires_verified_level(level, "standard"):
        required.extend(APP_CONTRACT_STANDARD_REQUIRED)
    if requires_verified_level(level, "full"):
        required.extend(APP_CONTRACT_FULL_REQUIRED)
    return required


def required_checker_trace_artifacts(level: str) -> list[str]:
    return [
        artifact
        for artifact in CHECKER_TRACE_ARTIFACTS
        if (
            artifact not in MODE_GATED_TRACE_ARTIFACTS
            or requires_verified_level(level, MODE_GATED_TRACE_ARTIFACTS[artifact])
        )
    ]


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off", "none"}:
            return False
    return bool(value)
