"""Model registry and route resolver endpoints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from open_deep_research_app.model_routes.resolver import (
    CANONICAL_MODEL_ROUTES,
    DEFAULT_BASE_MODEL,
    model_catalog,
    model_for_route,
    model_route_defaults,
    resolve_model_matrix,
    test_model_capabilities,
)
from open_deep_research_app.research_runs.domain.enums import ResearchArtifactType
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchRunRepository,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix

router = APIRouter(prefix="/api", tags=["model-routes"])


class ResolveModelRoutesRequest(BaseModel):
    model_matrix: WorkspaceModelMatrix = Field(default_factory=WorkspaceModelMatrix)


class TestModelRequest(BaseModel):
    model: str = Field(default=DEFAULT_BASE_MODEL)
    route: str | None = None
    capabilities: list[str] | None = None


@router.get("/models/catalog")
def get_model_catalog() -> dict:
    return {"items": model_catalog()}


@router.post("/models/test")
def test_model(body: TestModelRequest) -> dict:
    return test_model_capabilities(
        model=body.model,
        route=body.route,
        requested_capabilities=body.capabilities,
    )


@router.post("/models/test-all")
def test_all_models() -> dict:
    items = []
    for item in model_catalog():
        model = str(item.get("model") or "")
        if not model:
            continue
        items.append(test_model_capabilities(model=model))
    return {
        "items": items,
        "passed": sum(1 for item in items if item["status"] == "passed"),
        "total": len(items),
    }


@router.get("/model-routes/defaults")
def get_model_route_defaults() -> dict:
    return model_route_defaults()


@router.post("/model-routes/resolve")
def resolve_model_routes(body: ResolveModelRoutesRequest) -> dict:
    compact, resolved = resolve_model_matrix(body.model_matrix)
    return {
        "model_matrix": compact,
        "resolved_model_matrix": resolved,
    }


def _load_artifact_json_payload(artifact) -> dict[str, Any]:
    if artifact.content_json:
        return json.loads(artifact.content_json)
    if artifact.file_path:
        path = Path(artifact.file_path)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _config_value(config: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = config.get(key)
        if value is not None and value != "":
            return value
    return None


def _resolved_model_matrix_from_config(config: dict[str, Any]) -> dict[str, Any]:
    model_matrix = config.get("model_matrix")
    if isinstance(model_matrix, dict):
        try:
            _compact, resolved = resolve_model_matrix(
                WorkspaceModelMatrix.model_validate(model_matrix)
            )
            return resolved
        except Exception:
            pass

    base_model = str(
        _config_value(
            config,
            "base_model",
            "final_report_model",
            "summarization_model",
        )
        or DEFAULT_BASE_MODEL
    )
    try:
        _compact, resolved = resolve_model_matrix(
            WorkspaceModelMatrix(base_model=base_model)
        )
        return resolved
    except Exception:
        return {}


def _resolved_model_matrix_from_manifest(payload: dict[str, Any]) -> dict[str, Any]:
    resolved = payload.get("resolved_model_matrix")
    if isinstance(resolved, dict):
        return resolved

    canonical = payload.get("canonical_effective_config")
    if isinstance(canonical, dict):
        resolved = canonical.get("resolved_model_matrix")
        if isinstance(resolved, dict):
            return resolved
        inferred = _resolved_model_matrix_from_config(canonical)
        if inferred:
            return inferred

    snapshot = payload.get("config_snapshot")
    if isinstance(snapshot, dict):
        resolved = snapshot.get("resolved_model_matrix")
        if isinstance(resolved, dict):
            return resolved
        inferred = _resolved_model_matrix_from_config(snapshot)
        if inferred:
            return inferred

    return {}


def _resolved_model_matrix_from_run(run_id: str) -> dict[str, Any]:
    run = ResearchRunRepository().get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Research run not found")

    artifacts = ResearchArtifactRepository().list_by_run(run_id)
    run_manifests = [
        artifact
        for artifact in artifacts
        if artifact.artifact_type == ResearchArtifactType.run_manifest
    ]
    for artifact in run_manifests:
        payload = _load_artifact_json_payload(artifact)
        resolved = _resolved_model_matrix_from_manifest(payload)
        if resolved:
            return resolved

    for artifact in artifacts:
        payload = _load_artifact_json_payload(artifact)
        resolved = _resolved_model_matrix_from_manifest(payload)
        if resolved:
            return resolved

    return _resolved_model_matrix_from_config({})


@router.get("/model-routes/run/{run_id}")
def get_run_model_routes(run_id: str) -> dict:
    resolved = _resolved_model_matrix_from_run(run_id)
    items = []
    for route in CANONICAL_MODEL_ROUTES:
        route_config = resolved.get(route) or {}
        model = model_for_route(resolved, route, DEFAULT_BASE_MODEL)
        status = str(route_config.get("status") or "missing")
        items.append(
            {
                "route": route,
                "model": model,
                "source": route_config.get("source") or "fallback",
                "status": status,
                "test": test_model_capabilities(model=model, route=route),
            }
        )
    return {
        "run_id": run_id,
        "resolved_model_matrix": resolved,
        "routes": items,
    }
