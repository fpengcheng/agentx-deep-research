"""Phase 5.1 HTTP API acceptance tests — ResearchRun create/get/list/cancel/retry."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


@pytest.fixture
def client_and_workspaces(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))

    app_config._settings = None
    app = create_app()

    with TestClient(app) as client:
        client.get("/api/health")
        r = client.post("/api/workspaces", json={
            "title": "WS A", "slug": f"a-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_a_id = r.json()["workspace_id"]
        r_settings = client.get(f"/api/workspaces/{ws_a_id}/settings")
        sv_a_id = r_settings.json()["active_settings_version_id"]

        r = client.post("/api/workspaces", json={
            "title": "WS B", "slug": f"b-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_b_id = r.json()["workspace_id"]
        r_settings_b = client.get(f"/api/workspaces/{ws_b_id}/settings")
        sv_b_id = r_settings_b.json()["active_settings_version_id"]

        yield client, ws_a_id, sv_a_id, ws_b_id, sv_b_id


def _plan_content() -> dict:
    return {
        "title": "Test Plan",
        "research_question": "What is X?",
        "objective": "Assess X.",
        "scope": {"depth": "standard"},
        "exclusions": [],
        "key_questions": [
            {"key": "impact", "question": "Impact?", "priority": "required"},
        ],
        "constraints": {},
        "source_policy": {},
        "output_requirements": {},
        "assumptions": [],
        "clarifications": [],
    }


def _coverage_items() -> list[dict]:
    return [
        {
            "item_key": "impact", "title": "Impact", "description": "Assess impact.",
            "category": "background", "priority": "required",
            "acceptance_criteria": ["C"], "required_source_families": ["web"],
            "minimum_evidence_count": 1, "dependencies": [],
            "related_key_question_keys": ["impact"], "display_order": 0,
        },
    ]


def _create_plan(client, ws_id) -> tuple[str, str, str]:
    r = client.post(f"/api/workspaces/{ws_id}/research-plans",
                     json={"content": _plan_content(), "generation_method": "manual"})
    assert r.status_code == 201, r.text
    v = r.json()
    return v["research_plan_id"], v["plan_version_id"], v["content_hash"]


def _confirm_plan(client, ws_id, plan_id, version_id, content_hash):
    r = client.post(
        f"/api/workspaces/{ws_id}/research-plans/{plan_id}/versions/{version_id}/confirm",
        json={"expected_content_hash": content_hash},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _create_coverage(client, ws_id, plan_id, plan_version_id, items) -> tuple[str, str, str]:
    r = client.post(f"/api/workspaces/{ws_id}/research-plans/{plan_id}/coverage-plans",
                     json={"plan_version_id": plan_version_id, "items": items})
    assert r.status_code == 201, r.text
    v = r.json()
    return v["coverage_plan_id"], v["coverage_version_id"], v["content_hash"]


def _confirm_coverage(client, ws_id, cp_id, cv_id, ch):
    r = client.post(f"/api/workspaces/{ws_id}/coverage-plans/{cp_id}/versions/{cv_id}/confirm",
                     json={"expected_content_hash": ch})
    assert r.status_code == 200, r.text


def _compile_snapshot(client, ws_id, pv_id, cv_id, sv_id) -> str:
    r = client.post(f"/api/workspaces/{ws_id}/research-input-snapshots", json={
        "plan_version_id": pv_id, "coverage_version_id": cv_id,
        "settings_version_id": sv_id, "source_scope_mode": "all_ready",
    })
    assert r.status_code == 201, r.text
    return r.json()["snapshot_id"]


# --- Create Run ---


def test_create_run_returns_201(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    r = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
    })
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["status"] == "queued"
    assert data["workspace_id"] == ws_a
    assert data["current_attempt_number"] == 1
    assert data["current_attempt_id"] is not None


def test_create_run_idempotent(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    idem_key = f"idem-{uuid.uuid4().hex[:12]}"
    r1 = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
        "idempotency_key": idem_key,
    })
    assert r1.status_code == 201, r1.text
    run1_id = r1.json()["research_run_id"]

    # Verify the run is retrievable
    r = client.get(f"/api/workspaces/{ws_a}/research-runs/{run1_id}")
    assert r.status_code == 200, r.text
    assert r.json()["research_run_id"] == run1_id
    assert r.json()["idempotency_key"] == idem_key


# --- Get Run ---


def test_get_run_returns_correct_status(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    created = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
    })
    run_id = created.json()["research_run_id"]

    r = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["research_run_id"] == run_id
    assert data["status"] == "queued"
    assert data["workspace_id"] == ws_a


def test_run_not_found_404(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    r = client.get(f"/api/workspaces/{ws_a}/research-runs/nonexistent")
    assert r.status_code == 404, r.text


def test_cross_workspace_404(client_and_workspaces):
    client, ws_a, sv_a, ws_b, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    created = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
    })
    run_id = created.json()["research_run_id"]

    # Try to access run from ws_a via ws_b
    r = client.get(f"/api/workspaces/{ws_b}/research-runs/{run_id}")
    assert r.status_code == 404, r.text


# --- List Runs ---


def test_list_runs(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    client.post(f"/api/workspaces/{ws_a}/research-runs", json={"snapshot_id": snap_id})
    client.post(f"/api/workspaces/{ws_a}/research-runs", json={"snapshot_id": snap_id})

    r = client.get(f"/api/workspaces/{ws_a}/research-runs")
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["runs"]) == 2


# --- Cancel Run ---


def test_cancel_run(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    created = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
    })
    run_id = created.json()["research_run_id"]

    r = client.post(f"/api/workspaces/{ws_a}/research-runs/{run_id}/cancel")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "canceled"


# --- Retry Run ---


def test_retry_run(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
    snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

    created = client.post(f"/api/workspaces/{ws_a}/research-runs", json={
        "snapshot_id": snap_id,
    })
    run_id = created.json()["research_run_id"]

    # Need to mark the run as failed first via direct DB manipulation is not possible
    # through the API, but the cancel endpoint for queued runs makes them cancelable.
    # A canceled run is retryable. So we cancel first, then retry.
    client.post(f"/api/workspaces/{ws_a}/research-runs/{run_id}/cancel")

    r = client.post(f"/api/workspaces/{ws_a}/research-runs/{run_id}/retry")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "queued"
    assert data["new_attempt_number"] == 2
    assert data["new_attempt_id"] is not None
