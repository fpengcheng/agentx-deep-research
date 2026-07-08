from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client(tmp_path: Path) -> TestClient:
    app_config._settings = None
    app = create_app()
    return TestClient(app)


def test_create_workspace_initializes_manifest_settings_and_evidence_store(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        response = client.post(
            "/api/workspaces",
            json={
                "title": "Agentic RAG 系统设计调研",
                "description": "长期研究 Agentic RAG",
                "slug": "agentic-rag-research",
                "settings": {},
            },
        )
        assert response.status_code == 200
        body = response.json()
        workspace_id = body["workspace_id"]
        assert body["slug"] == "agentic-rag-research"
        assert body["status"] == "active"
        manifest_path = tmp_path / "data" / "workspaces" / workspace_id / "manifest.json"
        evidence_path = tmp_path / "data" / "workspaces" / workspace_id / "evidence.db"
        assert manifest_path.exists()
        assert evidence_path.exists()

        settings_response = client.get(f"/api/workspaces/{workspace_id}/settings")
        assert settings_response.status_code == 200
        settings_body = settings_response.json()
        assert settings_body["active_version"] == 1
        assert settings_body["settings"]["research_defaults"]["depth"] == "deep"
        assert settings_body["settings"]["research_defaults"]["model_matrix"][
            "base_model"
        ] == "deepseek:deepseek-v4-flash"

        health_response = client.get(f"/api/workspaces/{workspace_id}/health")
        assert health_response.status_code == 200
        health_body = health_response.json()
        assert health_body["status"] == "healthy"
        assert health_body["database"]["workspace_row"] is True
        assert health_body["storage"]["manifest"] is True
        assert health_body["evidence_store"]["exists"] is True


def test_workspace_settings_update_creates_new_immutable_version(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        create_response = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        )
        workspace_id = create_response.json()["workspace_id"]

        update_response = client.put(
            f"/api/workspaces/{workspace_id}/settings",
            json={
                "settings": {
                    "general": {"default_language": "en-US"},
                    "ingestion_policy": {
                        "parser_profile": "default",
                        "chunker_profile": "default",
                        "embedding_profile": "default",
                        "deduplicate_by_hash": True,
                    },
                    "qa_policy": {"mode": "evidence_only"},
                    "retrieval_policy": {"top_k": 12, "rerank_enabled": False},
                    "research_defaults": {
                        "research_profile": "dag_snippet",
                        "verifier_mode": "lite",
                    },
                    "storage_policy": {
                        "retain_deleted_source_evidence": True,
                    },
                }
            },
        )
        assert update_response.status_code == 200
        assert update_response.json()["version"] == 2

        versions_response = client.get(
            f"/api/workspaces/{workspace_id}/settings/versions"
        )
        assert versions_response.status_code == 200
        versions = versions_response.json()["items"]
        assert [item["version"] for item in versions] == [2, 1]
        assert versions[0]["settings"]["general"]["default_language"] == "en-US"
        assert versions[1]["settings"]["general"]["default_language"] == "zh-CN"


def test_invalid_settings_payload_is_rejected(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        ).json()["workspace_id"]

        response = client.put(
            f"/api/workspaces/{workspace_id}/settings",
            json={
                "settings": {
                    "general": {"default_language": "en-US"},
                    "ingestion_policy": {
                        "parser_profile": "default",
                        "chunker_profile": "default",
                        "embedding_profile": "default",
                        "deduplicate_by_hash": True,
                    },
                    "qa_policy": {"mode": "evidence_only"},
                    "retrieval_policy": {"top_k": "not-a-number", "rerank_enabled": False},
                    "research_defaults": {
                        "research_profile": "dag_snippet",
                        "verifier_mode": "lite",
                    },
                    "storage_policy": {
                        "retain_deleted_source_evidence": True,
                    },
                }
            },
        )
        assert response.status_code == 422


def test_workspace_protect_archive_restore_and_delete_lifecycle(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        create_response = client.post(
            "/api/workspaces",
            json={"title": "Lifecycle Workspace", "settings": {}},
        )
        workspace_id = create_response.json()["workspace_id"]

        archive_response = client.post(f"/api/workspaces/{workspace_id}/archive")
        assert archive_response.status_code == 200
        assert archive_response.json()["status"] == "archived"

        restore_response = client.post(f"/api/workspaces/{workspace_id}/restore")
        assert restore_response.status_code == 200
        assert restore_response.json()["status"] == "active"

        protect_response = client.post(f"/api/workspaces/{workspace_id}/protect")
        assert protect_response.status_code == 200
        assert protect_response.json()["protected_at"] is not None

        blocked_delete = client.delete(f"/api/workspaces/{workspace_id}")
        assert blocked_delete.status_code == 409
        assert blocked_delete.json()["error"]["code"] == "WORKSPACE_PROTECTED"

        unprotect_response = client.post(
            f"/api/workspaces/{workspace_id}/unprotect"
        )
        assert unprotect_response.status_code == 200
        assert unprotect_response.json()["protected_at"] is None

        delete_response = client.delete(f"/api/workspaces/{workspace_id}")
        assert delete_response.status_code == 200
        assert delete_response.json()["status"] == "deleted"
        workspace_dir = tmp_path / "data" / "workspaces" / workspace_id
        assert not workspace_dir.exists()


def test_two_workspaces_get_isolated_evidence_stores(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_a = client.post(
            "/api/workspaces", json={"title": "Workspace A", "settings": {}}
        ).json()
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()

        evidence_a = tmp_path / "data" / "workspaces" / workspace_a["workspace_id"] / "evidence.db"
        evidence_b = tmp_path / "data" / "workspaces" / workspace_b["workspace_id"] / "evidence.db"
        assert evidence_a.exists()
        assert evidence_b.exists()
        assert evidence_a != evidence_b


def test_missing_workspace_returns_not_found(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        response = client.get("/api/workspaces/missing-workspace")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "WORKSPACE_NOT_FOUND"


def test_explicit_workspace_slug_conflict_returns_conflict(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        payload = {
            "title": "Workspace A",
            "slug": "shared-slug",
            "settings": {},
        }
        first = client.post("/api/workspaces", json=payload)
        assert first.status_code == 200

        second = client.post(
            "/api/workspaces",
            json={"title": "Workspace B", "slug": "shared-slug", "settings": {}},
        )
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "WORKSPACE_SLUG_CONFLICT"


def test_deleted_workspace_is_no_longer_readable(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        ).json()[
            "workspace_id"
        ]
        delete_response = client.delete(f"/api/workspaces/{workspace_id}")
        assert delete_response.status_code == 200

        get_response = client.get(f"/api/workspaces/{workspace_id}")
        assert get_response.status_code == 404
        assert get_response.json()["error"]["code"] == "WORKSPACE_NOT_FOUND"

        health_response = client.get(f"/api/workspaces/{workspace_id}/health")
        assert health_response.status_code == 404
        assert health_response.json()["error"]["code"] == "WORKSPACE_NOT_FOUND"


def test_workspace_health_reports_unhealthy_when_manifest_missing(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        ).json()["workspace_id"]
        manifest_path = tmp_path / "data" / "workspaces" / workspace_id / "manifest.json"
        manifest_path.unlink()

        health_response = client.get(f"/api/workspaces/{workspace_id}/health")
        assert health_response.status_code == 200
        body = health_response.json()
        assert body["status"] == "unhealthy"
        assert "manifest_missing" in body["issues"]


def test_workspace_health_reports_degraded_when_evidence_store_missing(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        ).json()["workspace_id"]
        evidence_path = tmp_path / "data" / "workspaces" / workspace_id / "evidence.db"
        evidence_path.unlink()

        health_response = client.get(f"/api/workspaces/{workspace_id}/health")
        assert health_response.status_code == 200
        body = health_response.json()
        assert body["status"] == "degraded"
        assert "evidence_store_missing" in body["issues"]
