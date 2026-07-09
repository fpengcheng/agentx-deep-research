"""Resolve compact workspace model matrices into canonical AgentX routes."""

from __future__ import annotations

import os
from typing import Any

from open_deep_research.vlm import VISION_DEFAULT, vision_model_profiles
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix

DEFAULT_BASE_MODEL = "deepseek:deepseek-v4-flash"
DEFAULT_VISION_MODEL = VISION_DEFAULT
DEFAULT_EMBEDDING_MODEL = "text-embedding-v4"
DEFAULT_RERANKER_MODEL = "qwen-flash"

MODEL_ROUTE_GROUPS: dict[str, tuple[str, ...]] = {
    "planning": (
        "clarification",
        "research_brief_writer",
        "app_plan_draft",
        "coverage_planner",
        "app_coverage_draft",
        "dag_planner",
        "query_generator",
    ),
    "research": (
        "search_summarizer",
        "dag_task_runner",
        "task_compressor",
        "coverage_checker",
        "evidence_evaluator",
        "synthesis_engine",
        "insight_cards",
    ),
    "writer": (
        "claim_outline_writer",
        "final_writer",
        "citation_repair",
    ),
    "verifier": (
        "claim_extractor",
        "evidence_binder",
        "red_agent",
        "blue_agent",
        "active_search_query_builder",
        "iterative_retrieval",
    ),
    "qa": (
        "workspace_qa",
        "report_followup_qa",
    ),
    "media": (
        "media_description",
        "table_image_understanding",
    ),
    "embedding_rerank": (
        "embedding",
        "llm_reranker",
    ),
}

CANONICAL_MODEL_ROUTES: tuple[str, ...] = tuple(
    route for routes in MODEL_ROUTE_GROUPS.values() for route in routes
)

ROUTE_REQUIRED_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "embedding": ("embedding_ping",),
    "llm_reranker": ("reranker_ping",),
    "media_description": ("vision_ping",),
    "table_image_understanding": ("vision_ping",),
}

DEFAULT_REQUIRED_CAPABILITIES: tuple[str, ...] = ("chat_ping",)

STRUCTURED_OUTPUT_ROUTES: set[str] = {
    "coverage_planner",
    "dag_planner",
    "claim_extractor",
    "evidence_binder",
    "red_agent",
    "blue_agent",
}

LONG_CONTEXT_ROUTES: set[str] = {
    "claim_outline_writer",
    "final_writer",
    "citation_repair",
}


def model_route_defaults() -> dict[str, Any]:
    return {
        "default_base_model": DEFAULT_BASE_MODEL,
        "default_vision_model": DEFAULT_VISION_MODEL,
        "groups": {
            group: list(routes) for group, routes in MODEL_ROUTE_GROUPS.items()
        },
        "routes": list(CANONICAL_MODEL_ROUTES),
    }


def compact_model_matrix(matrix: WorkspaceModelMatrix) -> dict[str, Any]:
    return {
        "base_model": (matrix.base_model or DEFAULT_BASE_MODEL).strip()
        or DEFAULT_BASE_MODEL,
        "route_overrides": {
            key: value.model_dump(mode="json", exclude_none=True)
            for key, value in matrix.route_overrides.items()
        },
    }


def resolve_model_matrix(
    matrix: WorkspaceModelMatrix,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    base_model = (matrix.base_model or DEFAULT_BASE_MODEL).strip() or DEFAULT_BASE_MODEL
    resolved: dict[str, dict[str, Any]] = {}

    for route in CANONICAL_MODEL_ROUTES:
        route_override = matrix.route_overrides.get(route)
        group_override = next(
            (
                matrix.route_overrides[group]
                for group, routes in MODEL_ROUTE_GROUPS.items()
                if route in routes and group in matrix.route_overrides
            ),
            None,
        )
        override = route_override or group_override
        source = "base_model"
        route_model = base_model
        status = "configured"
        if route in MODEL_ROUTE_GROUPS["media"] and override is None:
            source = "vision_default"
            route_model = DEFAULT_VISION_MODEL
        if route == "embedding" and override is None:
            source = "embedding_default"
            route_model = DEFAULT_EMBEDDING_MODEL
        if route == "llm_reranker" and override is None:
            source = "reranker_default"
            route_model = DEFAULT_RERANKER_MODEL
        if override is not None:
            source = "route_override" if route_override is not None else "group_override"
            if override.mode == "disabled":
                status = "disabled"
                route_model = ""
            elif override.mode == "explicit" and override.model:
                route_model = override.model

        resolved[route] = {
            "model": route_model,
            "source": source,
            "status": status,
        }

    return compact_model_matrix(matrix), resolved


def model_for_route(
    resolved_model_matrix: dict[str, Any],
    route: str,
    fallback_model: str | None = None,
) -> str:
    fallback = fallback_model or DEFAULT_BASE_MODEL
    route_config = resolved_model_matrix.get(route) or {}
    if route_config.get("status") == "disabled":
        return fallback
    return str(route_config.get("model") or fallback)


def model_catalog() -> list[dict[str, Any]]:
    deepseek_configured = bool(os.environ.get("DEEPSEEK_API_KEY"))
    dashscope_configured = bool(os.environ.get("DASHSCOPE_API_KEY"))
    catalog = [
        {
            "model": DEFAULT_BASE_MODEL,
            "provider": "deepseek",
            "configured": deepseek_configured,
            "status": "available" if deepseek_configured else "unconfigured",
            "capabilities": [
                "chat_ping",
                "structured_output",
                "long_context",
            ],
        },
        {
            "model": DEFAULT_EMBEDDING_MODEL,
            "provider": "dashscope",
            "configured": dashscope_configured,
            "status": "available" if dashscope_configured else "unconfigured",
            "capabilities": ["embedding_ping"],
        },
        {
            "model": DEFAULT_RERANKER_MODEL,
            "provider": "dashscope",
            "configured": dashscope_configured,
            "status": "available" if dashscope_configured else "unconfigured",
            "capabilities": ["chat_ping", "reranker_ping"],
        },
    ]
    for profile_name, profile in vision_model_profiles().items():
        configured = bool(os.environ.get(str(profile["api_key_env"])))
        catalog.append(
            {
                "model": profile_name,
                "provider": profile["vendor"],
                "configured": configured,
                "status": "available" if configured else "unconfigured",
                "capabilities": ["vision_ping"],
                "model_id": profile["model"],
                "base_url": profile["base_url"],
            }
        )
    return catalog


def required_capabilities_for_route(route: str | None = None) -> list[str]:
    if route in ROUTE_REQUIRED_CAPABILITIES:
        return list(ROUTE_REQUIRED_CAPABILITIES[route])
    capabilities = list(DEFAULT_REQUIRED_CAPABILITIES)
    if route in STRUCTURED_OUTPUT_ROUTES:
        capabilities.append("structured_output")
    if route in LONG_CONTEXT_ROUTES:
        capabilities.append("long_context")
    return capabilities


def test_model_capabilities(
    *,
    model: str,
    route: str | None = None,
    requested_capabilities: list[str] | None = None,
) -> dict[str, Any]:
    catalog_by_model = {item["model"]: item for item in model_catalog()}
    item = catalog_by_model.get(model)
    required = requested_capabilities or required_capabilities_for_route(route)
    if item is None:
        return {
            "model": model,
            "route": route,
            "status": "unknown_model",
            "configured": False,
            "required_capabilities": required,
            "supported_capabilities": [],
            "missing_capabilities": required,
            "checks": [
                {
                    "name": capability,
                    "status": "unknown_model",
                }
                for capability in required
            ],
        }

    supported = set(item.get("capabilities") or [])
    configured = bool(item.get("configured"))
    missing = [capability for capability in required if capability not in supported]
    checks = []
    for capability in required:
        if capability in missing:
            status = "unsupported"
        elif not configured:
            status = "unconfigured"
        else:
            status = "passed"
        checks.append({"name": capability, "status": status})

    status = "passed"
    if missing:
        status = "unsupported"
    elif not configured:
        status = "unconfigured"

    return {
        "model": model,
        "route": route,
        "provider": item.get("provider"),
        "status": status,
        "configured": configured,
        "required_capabilities": required,
        "supported_capabilities": sorted(supported),
        "missing_capabilities": missing,
        "checks": checks,
    }
