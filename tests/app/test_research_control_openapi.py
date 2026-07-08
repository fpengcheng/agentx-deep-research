"""OpenAPI integration tests for Phase 4 research control endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


PHASE4_ENDPOINTS = {
    # Plan draft generation
    "/api/workspaces/{workspace_id}/research-plan-drafts/generate",
    # Research plan CRUD + versioning
    "/api/workspaces/{workspace_id}/research-plans",
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}",
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions",
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}",
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}/confirm",
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/archive",
    # Coverage draft generation
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-drafts/generate",
    # Coverage plan CRUD + versioning
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-plans",
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}",
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions",
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}",
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}/confirm",
    # Research input snapshot
    "/api/workspaces/{workspace_id}/research-input-snapshots",
    "/api/workspaces/{workspace_id}/research-input-snapshots/{snapshot_id}",
}

SNAPSHOT_PATHS = {
    "/api/workspaces/{workspace_id}/research-input-snapshots",
    "/api/workspaces/{workspace_id}/research-input-snapshots/{snapshot_id}",
}

BANNED_ENDPOINTS = {
    "/run",
    "/execute",
    "/start-research",
    "/api/run",
    "/api/execute",
    "/api/start-research",
}

BANNED_METHODS_FOR_SNAPSHOT = {"put", "patch", "delete"}


def test_phase4_endpoints_in_openapi(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        payload = response.json()
        paths = set(payload["paths"].keys())

    missing = PHASE4_ENDPOINTS - paths
    assert not missing, (
        f"Missing Phase 4 OpenAPI paths: {sorted(missing)}"
    )

    assert len(PHASE4_ENDPOINTS) == 15, (
        f"Expected 15 Phase 4 path templates, found {len(PHASE4_ENDPOINTS)}. "
        "Update PHASE4_ENDPOINTS if endpoints changed."
    )


def test_phase4_endpoints_exact_count_in_openapi(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        payload = response.json()
        paths = payload["paths"]

    found = {p for p in paths if p in PHASE4_ENDPOINTS}
    assert len(found) >= 15, (
        f"Expected at least 15 Phase 4 paths in OpenAPI, found {len(found)}: {sorted(found)}"
    )


def test_snapshot_has_no_put_patch_delete(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        payload = response.json()
        paths = payload["paths"]

    for snapshot_path in SNAPSHOT_PATHS:
        assert snapshot_path in paths, f"Snapshot path missing: {snapshot_path}"
        methods = {m.lower() for m in paths[snapshot_path].keys()}
        offending = methods & BANNED_METHODS_FOR_SNAPSHOT
        assert not offending, (
            f"Snapshot path {snapshot_path} has banned methods: {sorted(offending)}. "
            f"Allowed methods: {sorted(methods)}"
        )


def test_snapshot_get_list_and_post_exist(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        payload = response.json()
        paths = payload["paths"]

    snapshots_root = paths.get("/api/workspaces/{workspace_id}/research-input-snapshots", {})
    root_methods = {m.lower() for m in snapshots_root.keys()}
    assert "get" in root_methods, "Snapshot list GET missing"
    assert "post" in root_methods, "Snapshot compile POST missing"
    assert len(root_methods) == 2, f"Snapshot root should have exactly GET and POST, got {sorted(root_methods)}"

    snapshots_by_id = paths.get("/api/workspaces/{workspace_id}/research-input-snapshots/{snapshot_id}", {})
    id_methods = {m.lower() for m in snapshots_by_id.keys()}
    assert "get" in id_methods, "Snapshot single GET missing"
    assert len(id_methods) == 1, (
        f"Snapshot by ID should have exactly GET, got {sorted(id_methods)}"
    )


def test_banned_endpoints_do_not_exist(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        payload = response.json()
        paths = set(payload["paths"].keys())

    found_banned = BANNED_ENDPOINTS & paths
    assert not found_banned, (
        f"Banned endpoints found in OpenAPI: {sorted(found_banned)}"
    )


