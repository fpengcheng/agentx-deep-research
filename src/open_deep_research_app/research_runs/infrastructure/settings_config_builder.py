"""AgentXRunConfigBuilder — build RunnableConfig from settings version + execution input."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from open_deep_research_app.model_routes.resolver import (
    model_for_route,
    resolve_model_matrix,
)
from open_deep_research_app.research_runs.domain.models import ResearchExecutionInput
from open_deep_research_app.workspace.domain.settings import (
    WorkspaceResearchDefaults,
    WorkspaceSettingsPayload,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSettingsVersionRepository,
)

logger = logging.getLogger(__name__)


DEPTH_CONFIG: dict[str, dict[str, Any]] = {
    "deep": {
        "rag_profile": "dag_fulltext_claim_bound",
        "red_blue_enabled": False,
        "red_blue_mode": "off",
        "red_blue_enable_active_search": False,
        "red_blue_enable_iterative_retrieval": False,
        "red_blue_active_search_write_back": False,
    },
    "verified_lite": {
        "rag_profile": "dag_fulltext_claim_bound_verified",
        "red_blue_enabled": True,
        "red_blue_mode": "lite",
        "red_blue_enable_active_search": False,
        "red_blue_enable_iterative_retrieval": False,
        "red_blue_active_search_write_back": False,
    },
    "verified_standard": {
        "rag_profile": "dag_fulltext_claim_bound_verified",
        "red_blue_enabled": True,
        "red_blue_mode": "standard",
        "red_blue_enable_active_search": True,
        "red_blue_enable_iterative_retrieval": False,
        "red_blue_active_search_write_back": True,
    },
    "verified_full": {
        "rag_profile": "dag_fulltext_claim_bound_verified",
        "red_blue_enabled": True,
        "red_blue_mode": "full",
        "red_blue_enable_active_search": True,
        "red_blue_enable_iterative_retrieval": True,
        "red_blue_active_search_write_back": True,
    },
}

def _normalize_token(value: str | None) -> str:
    return (value or "").strip().lower().replace(" ", "_").replace("-", "_")


def _legacy_depth(research_defaults: WorkspaceResearchDefaults) -> str | None:
    verifier_mode = _normalize_token(research_defaults.verifier_mode)
    research_profile = _normalize_token(research_defaults.research_profile)

    if verifier_mode in {"lite", "standard", "full"}:
        return f"verified_{verifier_mode}"
    if (
        research_profile == "dag_fulltext_claim_bound_verified"
        or verifier_mode in {"deterministic_lite", "red_blue_lite"}
    ):
        return "verified_lite"
    if research_profile == "dag_fulltext_claim_bound":
        return "deep"
    return None


def _resolve_depth(research_defaults: WorkspaceResearchDefaults) -> str:
    depth = _normalize_token(research_defaults.depth)
    if depth in {"verified", "verified_standard"}:
        return "verified_standard"
    if depth in DEPTH_CONFIG:
        return depth
    return "deep"


def _source_policy_payload(source_policy: Any) -> dict[str, Any] | None:
    if source_policy is None:
        return None
    if hasattr(source_policy, "model_dump"):
        return source_policy.model_dump(mode="json")
    if isinstance(source_policy, dict):
        return dict(source_policy)
    return None


def _source_policy_family_allowlist(source_policy: Any) -> list[str]:
    payload = _source_policy_payload(source_policy) or {}
    excluded = set(payload.get("excluded_source_families") or [])
    hard_families = (
        payload.get("allowed_source_families")
        or payload.get("required_source_families")
        or []
    )
    return [
        str(family)
        for family in dict.fromkeys(hard_families)
        if family and family not in excluded
    ]


def _resolve_source_scope(
    *,
    research_defaults: WorkspaceResearchDefaults,
    execution_input: ResearchExecutionInput,
) -> tuple[str, bool, str]:
    source_policy = execution_input.source_policy
    retrieval_mode = getattr(source_policy, "retrieval_mode", None)

    if retrieval_mode == "workspace_only":
        return "workspace_only", False, "workspace_only"
    if retrieval_mode == "external_allowed":
        return "workspace_web", True, "external_allowed"
    if retrieval_mode == "web_for_gaps":
        return "web_for_gaps", True, "web_for_gaps"

    source_scope = _normalize_token(research_defaults.source_scope)
    if source_scope == "workspace_only":
        return "workspace_only", False, "workspace_only"
    if source_scope in {"workspace_web", "workspace_plus_web"}:
        return "workspace_web", True, "external_allowed"
    if source_scope == "web_for_gaps":
        return "web_for_gaps", True, "web_for_gaps"
    if not bool(execution_input.allow_external_search):
        return "workspace_only", False, "workspace_only"
    return "web_for_gaps", True, "hybrid"


def _resolve_review_mode(research_defaults: WorkspaceResearchDefaults) -> dict[str, Any]:
    review_mode = _normalize_token(research_defaults.review_mode)
    auto = review_mode == "auto"
    return {
        "review_mode": "auto" if auto else "guided",
        "auto_confirm_coverage_plan": auto,
        "auto_confirm_dag_plan": auto,
        "coverage_plan_review_seconds": 0 if auto else 60,
        "dag_plan_review_seconds": 0 if auto else 60,
    }


def _split_provider_model(model_route: str, *, default_provider: str, default_model: str) -> tuple[str, str]:
    raw = (model_route or "").strip()
    if ":" in raw:
        provider, model = raw.split(":", 1)
        return provider.strip() or default_provider, model.strip() or default_model
    return default_provider, raw or default_model


def _runtime_budget_contract(execution_input: ResearchExecutionInput) -> dict[str, Any]:
    rt = execution_input.runtime_config
    max_total_dynamic_tasks = 10
    return {
        "max_dag_tasks": rt.max_dag_tasks,
        "max_dag_concurrency": rt.max_dag_concurrency,
        "max_task_retries": 2,
        "dag_global_timeout": 600,
        "max_task_search_rounds": 3,
        "max_dynamic_revisions": 3,
        "max_total_dynamic_tasks": max_total_dynamic_tasks,
        "max_total_tasks": rt.max_dag_tasks + max_total_dynamic_tasks,
        "max_gap_repair_items": 3,
        "red_blue_max_claims": 50,
        "red_blue_max_claims_to_verify": 12,
        "red_blue_max_claims_to_revise": 6,
        "red_blue_max_active_search_claims": 3,
        "red_blue_active_search_top_k": 5,
        "red_blue_active_search_timeout": 120,
        "max_total_active_search": 12,
        "max_iterative_retrieval_rounds": 2,
        "red_blue_max_full_claims": 3,
        "red_blue_max_retrieval_rounds": 3,
        "red_blue_max_total_llm_calls": 30,
        "red_blue_timeout_seconds": 600,
    }


def _write_json_artifact(trace_dir: str, name: str, payload: dict[str, Any]) -> None:
    if not trace_dir:
        return
    try:
        path = Path(trace_dir)
        path.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
    except Exception:
        logger.warning("Failed to write %s under %s", name, trace_dir, exc_info=True)


class AgentXRunConfigBuilder:
    def __init__(
        self,
        settings_repo: WorkspaceSettingsVersionRepository,
    ):
        self._settings_repo = settings_repo

    def build(
        self,
        *,
        settings_version_id: str,
        execution_input: ResearchExecutionInput,
    ) -> dict[str, Any]:
        settings_version = self._settings_repo.get_by_id(settings_version_id)

        settings_payload_model = WorkspaceSettingsPayload()
        research_defaults = WorkspaceResearchDefaults()
        if settings_version:
            try:
                settings_payload = settings_version.get("settings", {})
                settings_payload_model = WorkspaceSettingsPayload(**settings_payload)
                research_defaults = settings_payload_model.research_defaults
            except Exception:
                logger.warning(
                    "Failed to parse settings version %s, using defaults",
                    settings_version_id,
                )

        depth = _resolve_depth(research_defaults)
        depth_config = DEPTH_CONFIG[depth]
        source_scope, allow_external_search, source_mode = _resolve_source_scope(
            research_defaults=research_defaults,
            execution_input=execution_input,
        )
        review_config = _resolve_review_mode(research_defaults)
        model_matrix, resolved_model_matrix = resolve_model_matrix(
            research_defaults.model_matrix
        )
        retrieval_source_families = _source_policy_family_allowlist(
            execution_input.source_policy
        )
        runtime_budgets = _runtime_budget_contract(execution_input)

        canonical_effective_config: dict[str, Any] = {
            "agentx_capability_version": "agentx_full_v1",
            "depth": depth,
            "review_mode": review_config["review_mode"],
            "source_scope": source_scope,
            "rag_profile": depth_config["rag_profile"],
            "red_blue_enabled": depth_config["red_blue_enabled"],
            "red_blue_mode": depth_config["red_blue_mode"],
            "red_blue_enable_active_search": depth_config[
                "red_blue_enable_active_search"
            ],
            "red_blue_enable_iterative_retrieval": depth_config[
                "red_blue_enable_iterative_retrieval"
            ],
            "red_blue_active_search_write_back": depth_config[
                "red_blue_active_search_write_back"
            ],
            "allow_external_search": allow_external_search,
            "source_mode": source_mode,
            "source_policy": _source_policy_payload(execution_input.source_policy),
            "retrieval_source_families": retrieval_source_families,
            "runtime_budgets": runtime_budgets,
            "model_matrix": model_matrix,
        }
        if (
            research_defaults.research_profile is not None
            or research_defaults.verifier_mode is not None
        ):
            canonical_effective_config["legacy_config_source"] = {
                "research_profile": research_defaults.research_profile,
                "verifier_mode": research_defaults.verifier_mode,
            }

        _write_json_artifact(
            execution_input.trace_dir,
            "canonical_effective_config.json",
            canonical_effective_config,
        )
        _write_json_artifact(
            execution_input.trace_dir,
            "resolved_model_matrix.json",
            {"resolved_model_matrix": resolved_model_matrix},
        )

        base_model = model_matrix["base_model"]
        research_model = model_for_route(
            resolved_model_matrix,
            "dag_task_runner",
            base_model,
        )
        summarization_model = model_for_route(
            resolved_model_matrix,
            "task_compressor",
            base_model,
        )
        final_report_model = model_for_route(
            resolved_model_matrix,
            "final_writer",
            base_model,
        )
        media_model_route = model_for_route(
            resolved_model_matrix,
            "media_description",
            settings_payload_model.ingestion_policy.vlm_provider,
        )
        media_provider, media_model = _split_provider_model(
            media_model_route,
            default_provider=settings_payload_model.ingestion_policy.vlm_provider,
            default_model=settings_payload_model.ingestion_policy.vlm_model,
        )
        configurable: dict[str, Any] = {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": False,
            "evidence_store_path": execution_input.evidence_store_path,
            "dag_trace_dir": execution_input.trace_dir,
            "research_brief": execution_input.research_brief,
            "rag_profile": depth_config["rag_profile"],
            "red_blue_enabled": depth_config["red_blue_enabled"],
            "red_blue_mode": depth_config["red_blue_mode"],
            "red_blue_enable_active_search": depth_config[
                "red_blue_enable_active_search"
            ],
            "red_blue_enable_iterative_retrieval": depth_config[
                "red_blue_enable_iterative_retrieval"
            ],
            "red_blue_active_search_write_back": depth_config[
                "red_blue_active_search_write_back"
            ],
            "allow_external_search": allow_external_search,
            "source_mode": source_mode,
            "canonical_effective_config": canonical_effective_config,
            "resolved_model_matrix": resolved_model_matrix,
            "agentx_capability_version": "agentx_full_v1",
            "summarization_model": summarization_model,
            "research_model": research_model,
            "final_report_model": final_report_model,
            "enable_vlm_media_enhancement": (
                settings_payload_model.ingestion_policy.enable_vlm_media_enhancement
            ),
            "vlm_provider": media_provider,
            "vlm_model": media_model,
            "vlm_base_url": settings_payload_model.ingestion_policy.vlm_base_url,
            "vlm_api_key_env": settings_payload_model.ingestion_policy.vlm_api_key_env,
            "vlm_timeout_seconds": (
                settings_payload_model.ingestion_policy.vlm_timeout_seconds
            ),
            "vlm_temperature": settings_payload_model.ingestion_policy.vlm_temperature,
            "vlm_max_tokens": settings_payload_model.ingestion_policy.vlm_max_tokens,
            "vlm_max_media_per_document": (
                settings_payload_model.ingestion_policy.vlm_max_media_per_document
            ),
        }
        configurable.update(runtime_budgets)
        if retrieval_source_families:
            configurable["retrieval_source_families"] = retrieval_source_families
        configurable.update(
            {
                key: value
                for key, value in review_config.items()
                if key != "review_mode"
            }
        )

        # Propagate runtime_config fields (Fix #13)
        rt = execution_input.runtime_config
        if rt.max_dag_tasks is not None:
            configurable["max_dag_tasks"] = rt.max_dag_tasks
        if rt.max_dag_concurrency is not None:
            configurable["max_concurrent_research_units"] = rt.max_dag_concurrency

        return {"configurable": configurable}
