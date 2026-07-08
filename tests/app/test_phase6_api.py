"""Phase 6 HTTP API tests using TestClient with workspace fixtures."""

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


@pytest.fixture
def client_and_ws(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))

    app_config._settings = None
    app = create_app()

    with TestClient(app) as client:
        client.get("/api/health")
        r = client.post("/api/workspaces", json={
            "title": "WS Test", "slug": f"ws-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_id = r.json()["workspace_id"]

        yield client, ws_id


def _create_plan_and_snapshot(client, ws_id):
    sv_id = client.get(f"/api/workspaces/{ws_id}/settings").json()["active_settings_version_id"]

    r = client.post(f"/api/workspaces/{ws_id}/research-plans",
                     json={"content": {
                         "title": "Test Plan", "research_question": "What is X?",
                         "objective": "Assess X.", "scope": {"depth": "standard"},
                         "exclusions": [], "key_questions": [
                             {"key": "impact", "question": "Impact?", "priority": "required"},
                         ], "constraints": {}, "source_policy": {},
                         "output_requirements": {}, "assumptions": [], "clarifications": [],
                     }, "generation_method": "manual"})
    assert r.status_code == 201, r.text
    resp = r.json()
    pid = resp["research_plan_id"]
    vid = resp["plan_version_id"]
    ch = resp["content_hash"]

    r = client.post(f"/api/workspaces/{ws_id}/research-plans/{pid}/versions/{vid}/confirm",
                     json={"expected_content_hash": ch})
    assert r.status_code == 200, r.text

    items = [{
        "item_key": "impact", "title": "Impact", "description": "Assess impact.",
        "category": "background", "priority": "required",
        "acceptance_criteria": ["C"], "required_source_families": ["web"],
        "minimum_evidence_count": 1, "dependencies": [],
        "related_key_question_keys": ["impact"], "display_order": 0,
    }]
    r = client.post(f"/api/workspaces/{ws_id}/research-plans/{pid}/coverage-plans",
                     json={"plan_version_id": vid, "items": items})
    assert r.status_code == 201, r.text
    cv = r.json()
    cpid = cv["coverage_plan_id"]
    cvid = cv["coverage_version_id"]
    cch = cv["content_hash"]

    r = client.post(f"/api/workspaces/{ws_id}/coverage-plans/{cpid}/versions/{cvid}/confirm",
                     json={"expected_content_hash": cch})
    assert r.status_code == 200, r.text

    r = client.post(f"/api/workspaces/{ws_id}/research-input-snapshots", json={
        "plan_version_id": vid, "coverage_version_id": cvid,
        "settings_version_id": sv_id, "source_scope_mode": "all_ready",
    })
    assert r.status_code == 201, r.text
    snap = r.json()
    snap_id = snap["snapshot_id"]

    r = client.post(f"/api/workspaces/{ws_id}/research-runs", json={
        "snapshot_id": snap_id,
    })
    if r.status_code in (404,):
        return None, snap_id

    assert r.status_code == 201, r.text
    run = r.json()
    run_id = run["research_run_id"]

    return run_id, snap_id


def test_get_lineage_returns_404_for_no_lineage(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get("/api/research-runs/nonexistent/lineage")
    assert r.status_code == 404


def test_get_rerun_options(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get("/api/research-runs/nonexistent/rerun-options")
    assert r.status_code in (404, 200)


def test_create_coverage_rerun_not_found_for_bad_run(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post("/api/research-runs/nonexistent/coverage-reruns", json={
        "target_coverage_ids": ["cov-1"],
        "reason": "test",
    })
    assert r.status_code == 404


def test_workspace_scoped_rerun_rejects_cross_workspace_run(client_and_ws):
    client, ws_a = client_and_ws
    r = client.post("/api/workspaces", json={
        "title": "WS Other", "slug": f"ws-other-{uuid.uuid4().hex[:8]}", "settings": {},
    })
    assert r.status_code == 200, r.text
    ws_b = r.json()["workspace_id"]

    run_a, _ = _create_plan_and_snapshot(client, ws_a)
    assert run_a is not None

    r = client.post(
        f"/api/workspaces/{ws_b}/research-runs/{run_a}/coverage-reruns",
        json={"target_coverage_ids": ["cov-1"], "reason": "cross workspace"},
    )

    assert r.status_code == 404


def test_task_rerun_can_be_repeated_without_snapshot_checksum_conflict(client_and_ws):
    client, ws_id = client_and_ws
    run_id, _ = _create_plan_and_snapshot(client, ws_id)
    assert run_id is not None

    first = client.post(
        f"/api/workspaces/{ws_id}/research-runs/{run_id}/task-reruns",
        json={"source_task_ids": ["T1"], "reason": "first task rerun"},
    )
    assert first.status_code == 202, first.text

    second = client.post(
        f"/api/workspaces/{ws_id}/research-runs/{run_id}/task-reruns",
        json={"source_task_ids": ["T1"], "reason": "second task rerun"},
    )
    assert second.status_code == 202, second.text

    first_body = first.json()
    second_body = second.json()
    assert first_body["child_snapshot_id"] != second_body["child_snapshot_id"]
    assert first_body["child_run_id"] != second_body["child_run_id"]


def test_workspace_scoped_report_version_rejects_cross_workspace_result_run(client_and_ws):
    client, ws_a = client_and_ws
    r = client.post("/api/workspaces", json={
        "title": "WS Other", "slug": f"ws-other-{uuid.uuid4().hex[:8]}", "settings": {},
    })
    assert r.status_code == 200, r.text
    ws_b = r.json()["workspace_id"]

    run_a, _ = _create_plan_and_snapshot(client, ws_a)
    run_b, _ = _create_plan_and_snapshot(client, ws_b)
    assert run_a is not None
    assert run_b is not None

    r = client.post(
        f"/api/workspaces/{ws_a}/research-runs/{run_a}/report-versions",
        json={"result_set_run_ids": [run_b]},
    )

    assert r.status_code == 404


def test_report_versions_list_empty_for_unknown_root(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get("/api/research-runs/nonexistent/report-versions")
    assert r.status_code in (200,)
    if r.status_code == 200:
        data = r.json()
        assert data.get("versions") is not None


def test_report_versions_workspace_scoped_endpoint(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get(f"/api/workspaces/{ws_id}/report-versions")
    assert r.status_code in (200,)
    data = r.json()
    assert "versions" in data


def test_materialize_report_version_reuses_completed_run_final_report(client_and_ws):
    client, ws_id = client_and_ws
    run_id, _ = _create_plan_and_snapshot(client, ws_id)
    assert run_id is not None

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    now = datetime.now(UTC).isoformat()
    full_report = (
        "# Full AgentX Report\n\n"
        "This is the completed backend report with claim-bound citations."
    )
    artifact_id = f"art-{uuid.uuid4().hex}"
    with sqlite3.connect(db_path) as conn:
        attempt_id = conn.execute(
            "SELECT current_attempt_id FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()[0]
        conn.execute(
            """
            INSERT INTO research_run_artifacts (
                artifact_id, research_run_id, attempt_id, artifact_type,
                schema_version, content_text, checksum, created_at
            ) VALUES (?, ?, ?, 'final_report', '1.0', ?, 'checksum-final', ?)
            """,
            (artifact_id, run_id, attempt_id, full_report, now),
        )
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'completed', outcome = 'complete',
                final_report_artifact_id = ?, completed_at = ?, updated_at = ?
            WHERE research_run_id = ?
            """,
            (artifact_id, now, now, run_id),
        )
        conn.execute(
            """
            UPDATE research_attempts
            SET status = 'completed', finished_at = ?
            WHERE attempt_id = ?
            """,
            (now, attempt_id),
        )

    created = client.post(
        f"/api/workspaces/{ws_id}/research-runs/{run_id}/report-versions",
        json={"result_set_run_ids": [run_id]},
    )
    assert created.status_code == 201, created.text
    report_version_id = created.json()["report_version_id"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE report_versions
            SET status = 'failed',
                error_code = 'TEST_MATERIALIZE_RETRY',
                error_message = 'failed before retry'
            WHERE report_version_id = ?
            """,
            (report_version_id,),
        )

    materialized = client.post(
        f"/api/workspaces/{ws_id}/report-versions/{report_version_id}/materialize"
    )
    assert materialized.status_code == 202, materialized.text
    assert materialized.json()["status"] == "completed"
    assert materialized.json()["error_code"] is None
    assert materialized.json()["error_message"] is None

    content = client.get(
        f"/api/workspaces/{ws_id}/report-versions/{report_version_id}/report"
    )
    assert content.status_code == 200, content.text
    assert content.json()["content_text"] == full_report


def test_verification_endpoints_return_404_for_bad_ids(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get(f"/api/workspaces/{ws_id}/verifications/nonexistent")
    assert r.status_code == 404

    r = client.get("/api/verifications/nonexistent")
    assert r.status_code == 404

    r = client.get("/api/verifications/nonexistent/findings")
    assert r.status_code == 404


def test_verification_rejects_non_lite_modes_for_workspace_flow(client_and_ws):
    client, ws_id = client_and_ws
    report_version_id = f"rv-{uuid.uuid4().hex}"
    now = datetime.now(UTC).isoformat()
    with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
        conn.execute(
            """
            INSERT INTO report_versions (
                report_version_id, workspace_id, root_run_id, version_number,
                status, source_set_checksum, created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, 1, 'completed', 'checksum', ?, ?, ?)
            """,
            (report_version_id, ws_id, "run-verifier-mode", now, now, now),
        )

    response = client.post(
        f"/api/workspaces/{ws_id}/report-versions/{report_version_id}/verifications",
        json={"verifier_mode": "standard"},
    )

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VERIFIER_LITE_UNSUPPORTED_MODE"
    assert error["details"]["requested_mode"] == "standard"
    assert error["details"]["allowed_modes"] == [
        "deterministic_lite",
        "semantic_lite",
        "existing_audit",
    ]


def test_verification_allows_existing_core_audit_mode(client_and_ws):
    client, ws_id = client_and_ws
    report_version_id = f"rv-{uuid.uuid4().hex}"
    now = datetime.now(UTC).isoformat()
    with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
        conn.execute(
            """
            INSERT INTO report_versions (
                report_version_id, workspace_id, root_run_id, version_number,
                status, source_set_checksum, created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, 1, 'completed', 'checksum-existing-audit', ?, ?, ?)
            """,
            (report_version_id, ws_id, "run-existing-audit", now, now, now),
        )

    response = client.post(
        f"/api/workspaces/{ws_id}/report-versions/{report_version_id}/verifications",
        json={"verifier_mode": "existing_audit"},
    )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["verifier_mode"] == "existing_audit"
    assert body["status"] == "queued"


def test_create_report_version_with_nonexistent_run(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post("/api/research-runs/nonexistent/report-versions", json={
        "result_set_run_ids": ["nonexistent"],
    })
    assert r.status_code in (404,)


def test_followup_context_endpoints(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post("/api/report-versions/nonexistent/follow-up-conversations", json={
        "conversation_id": "conv-test",
        "allow_workspace_latest": True,
    })
    assert r.status_code in (404,)


def test_revision_7_version(client_and_ws):
    client, ws_id = client_and_ws
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
