"""Phase 7 UI Read Model — cross-workspace isolation tests."""

from __future__ import annotations

import os
import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


@pytest.fixture
def client_and_two_workspaces(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))
    app_config._settings = None
    app = create_app()
    with TestClient(app) as client:
        client.get("/api/health")
        r1 = client.post("/api/workspaces", json={
            "title": "WS1", "slug": f"ws1-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        ws1 = r1.json()["workspace_id"]
        r2 = client.post("/api/workspaces", json={
            "title": "WS2", "slug": f"ws2-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        ws2 = r2.json()["workspace_id"]
        yield client, ws1, ws2


def _create_run_in_workspace(client, ws_id):
    """Create a minimal research run in the given workspace, return its run_id."""
    r = client.post(f"/api/workspaces/{ws_id}/research-plans", json={
        "content": {
            "title": "T", "research_question": "Q", "objective": "A",
            "scope": {"depth": "standard"}, "exclusions": [],
            "key_questions": [{"key": "k", "question": "?", "priority": "required"}],
            "constraints": {}, "source_policy": {}, "output_requirements": {},
            "assumptions": [], "clarifications": [],
        },
        "generation_method": "manual",
    })
    assert r.status_code == 201, f"plan create: {r.text}"
    plan = r.json()
    r = client.post(
        f"/api/workspaces/{ws_id}/research-plans/{plan['research_plan_id']}"
        f"/versions/{plan['plan_version_id']}/confirm",
        json={"expected_content_hash": plan["content_hash"]},
    )
    assert r.status_code == 200, f"plan confirm: {r.text}"

    r = client.post(
        f"/api/workspaces/{ws_id}/research-plans/{plan['research_plan_id']}"
        f"/coverage-plans",
        json={
            "plan_version_id": plan["plan_version_id"],
            "items": [{
                "item_key": "k", "title": "K", "description": "D",
                "category": "core", "priority": "required",
                "acceptance_criteria": ["X"], "required_source_families": ["web"],
                "minimum_evidence_count": 1, "dependencies": [], "display_order": 0,
                "related_key_question_keys": ["k"],
            }],
        },
    )
    assert r.status_code == 201, f"coverage create: {r.text}"
    cov = r.json()
    assert "coverage_plan_id" in cov, f"coverage keys: {sorted(cov.keys())}"
    assert "coverage_version_id" in cov, f"coverage keys: {sorted(cov.keys())}"
    r = client.post(
        f"/api/workspaces/{ws_id}/coverage-plans/{cov['coverage_plan_id']}"
        f"/versions/{cov['coverage_version_id']}/confirm",
        json={"expected_content_hash": cov["content_hash"]},
    )
    assert r.status_code == 200, f"coverage confirm: {r.text}"

    sv = client.get(f"/api/workspaces/{ws_id}/settings").json()
    r = client.post(f"/api/workspaces/{ws_id}/research-input-snapshots", json={
        "plan_version_id": plan["plan_version_id"],
        "coverage_version_id": cov["coverage_version_id"],
        "settings_version_id": sv["active_settings_version_id"],
    })
    assert r.status_code == 201, f"snapshot: {r.text}"
    r = client.post(f"/api/workspaces/{ws_id}/research-runs", json={
        "snapshot_id": r.json()["snapshot_id"],
    })
    assert r.status_code == 201, f"run create: {r.text}"
    return r.json()["research_run_id"]


class TestCrossWorkspaceIsolation:

    def test_run_from_other_workspace_403(self, client_and_two_workspaces):
        client, ws1, ws2 = client_and_two_workspaces
        run_id = _create_run_in_workspace(client, ws1)
        r = client.get(f"/api/workspaces/{ws2}/ui/research-runs/{run_id}")
        assert r.status_code == 403

    def test_run_audit_artifact_download_is_workspace_scoped(
        self,
        client_and_two_workspaces,
    ):
        client, ws1, ws2 = client_and_two_workspaces
        run_id = _create_run_in_workspace(client, ws1)
        with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
            row = conn.execute(
                "SELECT trace_dir FROM research_attempts WHERE research_run_id = ?",
                (run_id,),
            ).fetchone()
        assert row is not None
        trace_dir = Path(row[0])
        trace_dir.mkdir(parents=True, exist_ok=True)
        trace_file = trace_dir / "canonical_effective_config.json"
        trace_file.write_text('{"depth":"verified_full"}', encoding="utf-8")

        run_detail = client.get(f"/api/workspaces/{ws1}/ui/research-runs/{run_id}")
        artifact = run_detail.json()["audit"]["canonical_effective_config"]
        assert artifact["raw_url"] == (
            f"/api/workspaces/{ws1}/ui/research-runs/{run_id}"
            "/audit-artifacts/canonical_effective_config"
        )

        r = client.get(artifact["raw_url"])
        assert r.status_code == 200
        assert r.json()["depth"] == "verified_full"

        r = client.get(
            f"/api/workspaces/{ws2}/ui/research-runs/{run_id}"
            "/audit-artifacts/canonical_effective_config"
        )
        assert r.status_code == 403

    def test_report_from_other_workspace_403(self, client_and_two_workspaces):
        client, ws1, ws2 = client_and_two_workspaces
        run_id = _create_run_in_workspace(client, ws1)
        r = client.post(f"/api/workspaces/{ws1}/research-runs/{run_id}/report-versions", json={
            "result_set_run_ids": [run_id],
        })
        assert r.status_code == 201, f"report create: {r.text}"
        rv_id = r.json()["report_version_id"]
        r = client.get(f"/api/workspaces/{ws2}/ui/report-versions/{rv_id}")
        assert r.status_code == 403

    def test_nonexistent_workspace_404(self, client_and_two_workspaces):
        client, _, _ = client_and_two_workspaces
        r = client.get("/api/workspaces/deadbeef-dead-beef-dead-beefdeadbeef/ui/dashboard")
        assert r.status_code == 404
        r = client.get("/api/workspaces/deadbeef-dead-beef-dead-beefdeadbeef/ui/research-runs")
        assert r.status_code == 404
        r = client.get("/api/workspaces/deadbeef-dead-beef-dead-beefdeadbeef/ui/report-versions")
        assert r.status_code == 404
