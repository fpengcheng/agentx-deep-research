from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def test_openapi_includes_phase2_workspace_routes(tmp_path: Path, monkeypatch):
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

        expected_paths = {
            "/api/health",
            "/api/workspaces",
            "/api/workspaces/{workspace_id}",
            "/api/workspaces/{workspace_id}/health",
            "/api/workspaces/{workspace_id}/settings",
            "/api/workspaces/{workspace_id}/sources/url",
            "/api/workspaces/{workspace_id}/sources/text",
            "/api/workspaces/{workspace_id}/sources/file",
            "/api/workspaces/{workspace_id}/sources/pdf",
            "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks",
            "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}",
            "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks",
            "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/{chunk_id}",
            "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
            "/api/workspaces/{workspace_id}/ingestion-jobs",
            "/api/workspaces/{workspace_id}/conversations",
            "/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            "/api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
            "/api/workspaces/{workspace_id}/attachments/{attachment_id}/promote",
        }
        missing = expected_paths - set(paths)
        assert not missing, f"Missing OpenAPI paths: {sorted(missing)}"


def test_request_id_header_and_error_details_are_present(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        ok = client.get("/api/health")
        assert ok.status_code == 200
        assert ok.headers.get("X-Request-ID")

        err = client.get("/api/workspaces/missing")
        assert err.status_code == 404
        body = err.json()
        assert body["error"]["details"].get("request_id")
