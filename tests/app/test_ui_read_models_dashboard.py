"""Phase 7 UI Read Model — dashboard endpoint tests."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


@pytest.fixture
def client_and_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))
    app_config._settings = None
    app = create_app()
    with TestClient(app) as client:
        client.get("/api/health")
        r = client.post("/api/workspaces", json={
            "title": "UI Dashboard Test",
            "slug": f"ui-dash-{uuid.uuid4().hex[:8]}",
            "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_id = r.json()["workspace_id"]
        yield client, ws_id


class TestDashboardEndpoint:
    """GET /api/workspaces/{ws}/ui/dashboard"""

    def test_empty_workspace_returns_summary(self, client_and_workspace):
        client, ws_id = client_and_workspace
        r = client.get(f"/api/workspaces/{ws_id}/ui/dashboard")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["workspace"]["workspace_id"] == ws_id
        assert data["source_summary"]["total"] == 0
        assert data["conversation_summary"]["total"] == 0
        assert data["research_summary"]["total_runs"] == 0
        assert data["report_summary"]["total"] == 0
        assert data["verification_summary"]["total"] == 0

    def test_archived_workspace_rejected(self, client_and_workspace):
        client, ws_id = client_and_workspace
        client.post(f"/api/workspaces/{ws_id}/archive")
        r = client.get(f"/api/workspaces/{ws_id}/ui/dashboard")
        assert r.status_code == 404

    def test_nonexistent_workspace_404(self, client_and_workspace):
        client, _ = client_and_workspace
        r = client.get("/api/workspaces/nonexistent/ui/dashboard")
        assert r.status_code == 404

    def test_dashboard_reflects_ingested_sources(self, client_and_workspace):
        client, ws_id = client_and_workspace
        # Ingest a source
        client.post(f"/api/workspaces/{ws_id}/sources/text", json={
            "title": "Test Doc", "text": "Hello world content for testing.",
        })
        r = client.get(f"/api/workspaces/{ws_id}/ui/dashboard")
        assert r.status_code == 200
        data = r.json()
        assert data["source_summary"]["total"] >= 1

    def test_dashboard_reflects_runs(self, client_and_workspace):
        client, ws_id = client_and_workspace
        # Create plan, snapshot, run
        r = client.post(f"/api/workspaces/{ws_id}/research-plans", json={
            "content": {
                "title": "Test", "research_question": "Q?", "objective": "A",
                "scope": {"depth": "standard"}, "exclusions": [],
                "key_questions": [{"key": "k", "question": "?", "priority": "required"}],
                "constraints": {}, "source_policy": {}, "output_requirements": {},
                "assumptions": [], "clarifications": [],
            },
            "generation_method": "manual",
        })
        plan = r.json()
        client.post(
            f"/api/workspaces/{ws_id}/research-plans/{plan['research_plan_id']}"
            f"/versions/{plan['plan_version_id']}/confirm",
            json={"expected_content_hash": plan["content_hash"]},
        )
        r = client.post(
            f"/api/workspaces/{ws_id}/research-plans/{plan['research_plan_id']}"
            f"/coverage-plans",
            json={
                "plan_version_id": plan["plan_version_id"],
                "items": [{
                    "item_key": "k", "title": "K", "description": "D",
                    "category": "core", "priority": "required",
                    "acceptance_criteria": ["X"], "required_source_families": ["web"],
                    "minimum_evidence_count": 1, "dependencies": [],
                    "related_key_question_keys": ["k"], "display_order": 0,
                }],
            },
        )
        cov = r.json()
        client.post(
            f"/api/workspaces/{ws_id}/coverage-plans/{cov['coverage_plan_id']}"
            f"/versions/{cov['coverage_version_id']}/confirm",
            json={"expected_content_hash": cov["content_hash"]},
        )
        r_settings = client.get(f"/api/workspaces/{ws_id}/settings")
        sv_id = r_settings.json()["active_settings_version_id"]
        r = client.post(f"/api/workspaces/{ws_id}/research-input-snapshots", json={
            "plan_version_id": plan["plan_version_id"],
            "coverage_version_id": cov["coverage_version_id"],
            "settings_version_id": sv_id,
            "source_scope_mode": "all_ready",
        })
        snap_id = r.json()["snapshot_id"]
        client.post(f"/api/workspaces/{ws_id}/research-runs", json={
            "snapshot_id": snap_id,
        })

        r = client.get(f"/api/workspaces/{ws_id}/ui/dashboard")
        assert r.status_code == 200
        data = r.json()
        assert data["research_summary"]["total_runs"] >= 1
