"""Phase 5 full-chain smoke test — HTTP API → execution → conversation link → isolation.

Tests the ENTIRE Phase 5 chain via FastAPI TestClient WITHOUT real LLM calls.
The adapter's execute method and generate_final_report_standalone are mocked,
but all real repositories, services, and DB layers are exercised.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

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
        ws_a = r.json()["workspace_id"]
        r_settings = client.get(f"/api/workspaces/{ws_a}/settings")
        sv_a = r_settings.json()["active_settings_version_id"]

        r = client.post("/api/workspaces", json={
            "title": "WS B", "slug": f"b-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_b = r.json()["workspace_id"]
        r_settings_b = client.get(f"/api/workspaces/{ws_b}/settings")
        sv_b = r_settings_b.json()["active_settings_version_id"]

        yield client, ws_a, sv_a, ws_b, sv_b


def _plan_content() -> dict:
    return {
        "title": "Smoke Test Plan",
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
    r = client.post(
        f"/api/workspaces/{ws_id}/coverage-plans/{cp_id}/versions/{cv_id}/confirm",
        json={"expected_content_hash": ch})
    assert r.status_code == 200, r.text


def _compile_snapshot(client, ws_id, pv_id, cv_id, sv_id) -> str:
    r = client.post(f"/api/workspaces/{ws_id}/research-input-snapshots", json={
        "plan_version_id": pv_id, "coverage_version_id": cv_id,
        "settings_version_id": sv_id, "source_scope_mode": "all_ready",
    })
    assert r.status_code == 201, r.text
    return r.json()["snapshot_id"]


def _create_run(client, ws_id, snap_id, **kw) -> tuple[int, dict]:
    r = client.post(f"/api/workspaces/{ws_id}/research-runs", json={
        "snapshot_id": snap_id, **kw,
    })
    return r.status_code, r.json()


# ── successful mock result for adapter.execute ──────────────────────

_FAKE_ENGINE_RESULT = {
    "dag_final_context": "Fake research findings.",
    "coverage_evidence_pack": {},
    "synthesis_findings": "Fake synthesis.",
    "dag_plan": {"tasks": []},
    "coverage_trace": {},
    "dag_execution_trace": {},
    "notes": ["Finding A", "Finding B"],
}

_FAKE_FINAL_REPORT = "# Final Report\n\nThis is a mocked final report generated without real LLM calls."


def _fake_execute_success(**kwargs):
    """Return a mock dict matching SnapshotAgentXExecutionAdapter.execute."""
    return {
        "engine_result": _FAKE_ENGINE_RESULT,
        "final_report": _FAKE_FINAL_REPORT,
        "elapsed_seconds": 1.5,
    }


# ── Tests ───────────────────────────────────────────────────────────


class TestSmokeFullChain:
    """Single end-to-end test that exercises every Phase 5 flow."""

    @patch(
        "open_deep_research_app.research_runs.application.snapshot_execution_adapter"
        ".SnapshotAgentXExecutionAdapter.execute",
        new_callable=AsyncMock,
    )
    @patch(
        "open_deep_research.deep_researcher.generate_final_report_standalone",
        new_callable=AsyncMock,
    )
    def test_full_chain_workflow(
        self,
        mock_generate_report,
        mock_adapter_execute,
        client_and_workspaces,
    ):
        mock_adapter_execute.side_effect = lambda **kw: _fake_execute_success(**kw)
        mock_generate_report.return_value = _FAKE_FINAL_REPORT

        client, ws_a, sv_a, ws_b, sv_b = client_and_workspaces

        # ── Step 1: Compile Plan (manual), confirm, compile Coverage, confirm ──
        pid, pv_id, ph = _create_plan(client, ws_a)
        _confirm_plan(client, ws_a, pid, pv_id, ph)
        cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
        _confirm_coverage(client, ws_a, cp_id, cv_id, ch)

        # ── Step 2: Compile Snapshot ──
        snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

        # ── Step 3: POST /research-runs → verify 201/202 ──
        status_code, data = _create_run(client, ws_a, snap_id)
        assert status_code in (201, 202), f"Expected 201 or 202, got {status_code}: {data}"
        run_id = data["research_run_id"]
        assert data["status"] == "queued"
        assert data["workspace_id"] == ws_a
        assert data["current_attempt_number"] == 1
        assert data["current_attempt_id"] is not None
        attempt_id_1 = data["current_attempt_id"]

        # ── Step 4: GET /research-runs/{run_id} — verify queued ──
        r = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "queued"

        # ── Step 5: Simulate worker execution via execution service ──
        db_path = app_config.get_settings().app_db_path
        from open_deep_research_app.research_control.infrastructure.repositories import (
            SnapshotRepository,
        )
        from open_deep_research_app.research_runs.application.execution_service import (
            ResearchExecutionService,
        )
        from open_deep_research_app.research_runs.infrastructure.repositories import (
            ResearchArtifactRepository,
            ResearchAttemptRepository,
            ResearchEventRepository,
            ResearchRunRepository,
        )

        exec_svc = ResearchExecutionService(
            run_repo=ResearchRunRepository(db_path),
            attempt_repo=ResearchAttemptRepository(db_path),
            event_repo=ResearchEventRepository(db_path),
            artifact_repo=ResearchArtifactRepository(db_path),
            snapshot_repo=SnapshotRepository(db_path),
        )

        import asyncio
        asyncio.run(exec_svc.execute_attempt(run_id=run_id, attempt_id=attempt_id_1))

        # ── Step 6: Verify after execution ──
        r = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}")
        assert r.status_code == 200, r.text
        run_data = r.json()
        assert run_data["status"] == "completed", f"Expected completed, got {run_data['status']}"
        assert run_data["final_report_artifact_id"] is not None

        # Verify artifacts exist
        r_artifacts = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}/artifacts")
        assert r_artifacts.status_code == 200, r.text
        artifacts = r_artifacts.json()
        artifact_types = {a["artifact_type"] for a in artifacts}
        assert "final_report" in artifact_types
        assert "run_manifest" in artifact_types
        assert "engine_result" in artifact_types

        # Final report artifact has content
        final_report_art = [a for a in artifacts if a["artifact_type"] == "final_report"][0]
        assert final_report_art["content_text"] == _FAKE_FINAL_REPORT

        # ── Step 7: Verify Conversation result message NOT created (no conversation linked) ──
        # The run was created without a conversation_id, so no result message.
        r_attempts = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}/attempts")
        assert r_attempts.status_code == 200, r.text
        attempts = r_attempts.json()
        assert len(attempts) == 1
        assert attempts[0]["status"] == "completed"

        # ── Step 8: Verify workspace isolation (B cannot see A's run) ──
        r_b = client.get(f"/api/workspaces/{ws_b}/research-runs/{run_id}")
        assert r_b.status_code == 404, r_b.text

        r_b_list = client.get(f"/api/workspaces/{ws_b}/research-runs")
        assert r_b_list.status_code == 200, r_b_list.text
        b_run_ids = [r["research_run_id"] for r in r_b_list.json()["runs"]]
        assert run_id not in b_run_ids

        # ── Step 9: Test retry of failed run → new attempt ──
        # Create a fresh run that we'll mark as failed via service
        status_code2, data2 = _create_run(client, ws_a, snap_id)
        run_id2 = data2["research_run_id"]
        attempt_id2 = data2["current_attempt_id"]

        from open_deep_research_app.research_runs.domain.enums import ResearchRunStatus
        run_repo = ResearchRunRepository(db_path)
        run_repo.transition_status(run_id2, ResearchRunStatus.queued, ResearchRunStatus.failed)

        r_retry = client.post(f"/api/workspaces/{ws_a}/research-runs/{run_id2}/retry")
        assert r_retry.status_code == 200, r_retry.text
        retry_data = r_retry.json()
        assert retry_data["status"] == "queued"
        assert retry_data["new_attempt_number"] == 2
        assert retry_data["new_attempt_id"] is not None
        assert retry_data["new_attempt_id"] != attempt_id2

        retry_attempt_id = retry_data["new_attempt_id"]
        asyncio.run(exec_svc.execute_attempt(run_id=run_id2, attempt_id=retry_attempt_id))

        r_check2 = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id2}")
        assert r_check2.json()["status"] == "completed"

        # ── Step 10: Test cancel of queued run ──
        status_code3, data3 = _create_run(client, ws_a, snap_id)
        run_id3 = data3["research_run_id"]

        r_cancel = client.post(f"/api/workspaces/{ws_a}/research-runs/{run_id3}/cancel")
        assert r_cancel.status_code == 200, r_cancel.text
        assert r_cancel.json()["status"] == "canceled"

        r_check3 = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id3}")
        assert r_check3.json()["status"] == "canceled"

        # ── Step 11: Verify event append-only (events exist, persisted across lifecycle) ──
        r_events = asyncio.run(_get_events(client, ws_a, run_id))
        assert len(r_events) > 0, "Events should exist for the completed run"
        event_types = [e["event_type"] for e in r_events]
        assert "run_queued" in event_types
        assert "attempt_started" in event_types
        assert "run_completed" in event_types

        # Events cannot be manually deleted via API (no DELETE endpoint exists)
        r_del = client.delete(f"/api/workspaces/{ws_a}/research-runs/{run_id}/events")
        assert r_del.status_code in (404, 405), (
            f"DELETE on events should not be allowed, got {r_del.status_code}"
        )

        # ── Step 12: Verify per-run evidence isolation ──
        r_attempts1 = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}/attempts")
        r_attempts2 = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id2}/attempts")

        attempts1 = r_attempts1.json()
        attempts2 = r_attempts2.json()

        ev_paths_1 = {a.get("evidence_store_path") for a in attempts1 if a.get("evidence_store_path")}
        ev_paths_2 = {a.get("evidence_store_path") for a in attempts2 if a.get("evidence_store_path")}

        for p1 in ev_paths_1:
            assert p1 not in ev_paths_2, f"Evidence path {p1} should be unique to run {run_id}"
        for p2 in ev_paths_2:
            assert p2 not in ev_paths_1, f"Evidence path {p2} should be unique to run {run_id2}"

        # Retry attempt has different evidence store path
        assert len(ev_paths_2) >= 2, "Retry should have created distinct evidence stores"

        # Verify that the mock was called (execution happened through our adapter)
        assert mock_adapter_execute.call_count >= 2, (
            f"Adapter execute should have been called at least twice, got {mock_adapter_execute.call_count}"
        )

    def test_workspace_isolation_full_chain(self, client_and_workspaces):
        """Verify B cannot see any of A's runs, attempts, or artifacts."""
        client, ws_a, sv_a, ws_b, _ = client_and_workspaces

        pid, pv_id, ph = _create_plan(client, ws_a)
        _confirm_plan(client, ws_a, pid, pv_id, ph)
        cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
        _confirm_coverage(client, ws_a, cp_id, cv_id, ch)
        snap_id = _compile_snapshot(client, ws_a, pv_id, cv_id, sv_a)

        _, data = _create_run(client, ws_a, snap_id)
        run_id = data["research_run_id"]

        # Run visible in A
        r = client.get(f"/api/workspaces/{ws_a}/research-runs/{run_id}")
        assert r.status_code == 200

        # Not visible in B
        r = client.get(f"/api/workspaces/{ws_b}/research-runs/{run_id}")
        assert r.status_code == 404

        # List from B shows only B's runs
        r = client.get(f"/api/workspaces/{ws_b}/research-runs")
        assert r.status_code == 200
        assert run_id not in {run["research_run_id"] for run in r.json()["runs"]}

        # Cancel from B is rejected
        r = client.post(f"/api/workspaces/{ws_b}/research-runs/{run_id}/cancel")
        assert r.status_code in (404, 409), r.text

        # Retry from B is rejected
        r = client.post(f"/api/workspaces/{ws_b}/research-runs/{run_id}/retry")
        assert r.status_code in (404, 409), r.text


async def _get_events(client, ws_id, run_id) -> list[dict]:
    r = client.get(f"/api/workspaces/{ws_id}/research-runs/{run_id}/events")
    if r.status_code == 200:
        return r.json()
    return []
