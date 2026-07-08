"""Phase 4 HTTP API acceptance tests — full Plan → Coverage → Snapshot flow."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app
from open_deep_research_app.research_control.domain.enums import CoveragePriority
from open_deep_research_app.research_control.domain.models import (
    KeyResearchQuestion,
    ResearchPlanContent,
    ResearchScope,
)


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
        sv_a = client.get(f"/api/workspaces/{ws_a}/settings").json()["active_settings_version_id"]

        r = client.post("/api/workspaces", json={
            "title": "WS B", "slug": f"b-{uuid.uuid4().hex[:8]}", "settings": {},
        })
        assert r.status_code == 200, r.text
        ws_b = r.json()["workspace_id"]
        sv_b = client.get(f"/api/workspaces/{ws_b}/settings").json()["active_settings_version_id"]

        yield client, ws_a, sv_a, ws_b, sv_b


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


def _fake_plan(*a, **kw):
    return ResearchPlanContent(
        title="Fake Plan", research_question="Q?", objective="O.",
        scope=ResearchScope(depth="standard"),
        key_questions=[KeyResearchQuestion(key="impact", question="Q?", priority=CoveragePriority.required)],
        clarifications=[],
    )


def _fake_cov_items(*a, **kw):
    return _coverage_items()


def _create_plan(client, ws_id) -> tuple[str, str, str, str]:
    r = client.post(f"/api/workspaces/{ws_id}/research-plans",
                     json={"content": _plan_content(), "generation_method": "manual"})
    assert r.status_code == 201, r.text
    v = r.json()
    return v["research_plan_id"], v["plan_version_id"], v["content_hash"], v


def _confirm_plan(client, ws_id, plan_id, version_id, content_hash):
    r = client.post(
        f"/api/workspaces/{ws_id}/research-plans/{plan_id}/versions/{version_id}/confirm",
        json={"expected_content_hash": content_hash},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "confirmed"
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
    assert r.json()["status"] == "confirmed"


# ============================================================
def test_plan_preview_does_not_write_db(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces

    with patch("open_deep_research_app.research_control.application.plan_service.generate_plan_draft",
               return_value=_fake_plan()):
        r = client.post(f"/api/workspaces/{ws_a}/research-plan-drafts/generate",
                         json={"research_question": "Test?"})
        assert r.status_code == 200, r.text
        assert r.json()["content"]["title"] == "Fake Plan"

    plans_r = client.get(f"/api/workspaces/{ws_a}/research-plans")
    assert plans_r.json() == [], "Draft preview must not create any plan"


def test_plan_create_edit_confirm_flow(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    pid, vid, ch, _ = _create_plan(client, ws_a)

    r = client.get(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions")
    assert len(r.json()) == 1

    content = _plan_content()
    content["title"] = "Updated"
    r = client.put(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{vid}",
                    json={"expected_content_hash": "wrong", "content": content})
    assert r.status_code in (409, 422), r.text

    r = client.put(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{vid}",
                    json={"expected_content_hash": ch, "content": content})
    assert r.status_code == 200, r.text
    new_ch = r.json()["content_hash"]

    _confirm_plan(client, ws_a, pid, vid, new_ch)

    content["title"] = "ModAfterConfirm"
    r = client.put(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{vid}",
                    json={"expected_content_hash": new_ch, "content": content})
    assert r.status_code in (409, 422), f"Confirmed should not be editable: {r.status_code}"


def test_plan_confirm_rejects_open_clarification(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    content = _plan_content()
    content["clarifications"] = [{"key": "c1", "question": "Q?", "field_path": "scope", "status": "open"}]
    r = client.post(f"/api/workspaces/{ws_a}/research-plans",
                     json={"content": content, "generation_method": "manual"})
    assert r.status_code == 201, r.text
    pid = r.json()["research_plan_id"]
    vid = r.json()["plan_version_id"]
    ch = r.json()["content_hash"]

    r = client.post(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{vid}/confirm",
                     json={"expected_content_hash": ch})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "PLAN_VALIDATION_FAILED"

    content["clarifications"] = [{"key": "c1", "question": "Q?", "field_path": "scope",
                                   "status": "resolved", "resolution": "Done"}]
    r = client.put(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{vid}",
                    json={"expected_content_hash": ch, "content": content})
    assert r.status_code == 200, r.text
    new_ch = r.json()["content_hash"]
    _confirm_plan(client, ws_a, pid, vid, new_ch)


def test_coverage_crud_flow(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    pid, pv_id, ph, _ = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)

    with patch("open_deep_research_app.research_control.application.coverage_service.generate_coverage_draft",
               return_value=_fake_cov_items()):
        r = client.post(f"/api/workspaces/{ws_a}/research-plans/{pid}/coverage-drafts/generate",
                         json={"plan_version_id": pv_id})
        assert r.status_code == 200, r.text

    items = _coverage_items()
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, items)

    items[0]["title"] = "Updated"
    r = client.put(f"/api/workspaces/{ws_a}/coverage-plans/{cp_id}/versions/{cv_id}",
                    json={"expected_content_hash": ch, "items": items})
    assert r.status_code == 200, r.text
    new_ch = r.json()["content_hash"]

    _confirm_coverage(client, ws_a, cp_id, cv_id, new_ch)


def test_coverage_confirm_rejects_dependency_cycle(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    content = _plan_content()
    content["key_questions"].append({"key": "method", "question": "Q?", "priority": "high"})
    r = client.post(f"/api/workspaces/{ws_a}/research-plans", json={"content": content, "generation_method": "manual"})
    pid, pv_id, ph = r.json()["research_plan_id"], r.json()["plan_version_id"], r.json()["content_hash"]
    _confirm_plan(client, ws_a, pid, pv_id, ph)

    items = [
        {"item_key": "A", "title": "A", "description": "A", "category": "background", "priority": "required",
         "acceptance_criteria": ["C"], "required_source_families": ["web"], "minimum_evidence_count": 1,
         "dependencies": ["B"], "related_key_question_keys": ["impact"], "display_order": 0},
        {"item_key": "B", "title": "B", "description": "B", "category": "background", "priority": "high",
         "acceptance_criteria": ["C"], "required_source_families": ["web"], "minimum_evidence_count": 1,
         "dependencies": ["A"], "related_key_question_keys": ["method"], "display_order": 1},
    ]
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, items)
    r = client.post(f"/api/workspaces/{ws_a}/coverage-plans/{cp_id}/versions/{cv_id}/confirm",
                     json={"expected_content_hash": ch})
    assert r.status_code == 422, r.text


def test_snapshot_compile_and_reuse(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv_id, ph, _ = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv_id, ph)
    cp_id, cv_id, ch = _create_coverage(client, ws_a, pid, pv_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv_id, ch)

    r = client.post(f"/api/workspaces/{ws_a}/research-input-snapshots", json={
        "plan_version_id": pv_id, "coverage_version_id": cv_id,
        "settings_version_id": sv_a, "source_scope_mode": "all_ready",
    })
    assert r.status_code == 201, r.text
    snap = r.json()
    assert snap["schema_version"] == "1.0"
    assert snap["compiler_version"] == "phase4-compiler-v1"
    assert len(snap["research_brief_override"]) > 0
    checksum = snap["checksum"]
    snap_id = snap["snapshot_id"]

    r2 = client.post(f"/api/workspaces/{ws_a}/research-input-snapshots", json={
        "plan_version_id": pv_id, "coverage_version_id": cv_id,
        "settings_version_id": sv_a, "source_scope_mode": "all_ready",
    })
    assert r2.json()["snapshot_id"] == snap_id
    assert r2.json()["checksum"] == checksum

    r_explicit_empty = client.post(f"/api/workspaces/{ws_a}/research-input-snapshots", json={
        "plan_version_id": pv_id, "coverage_version_id": cv_id,
        "settings_version_id": sv_a, "source_scope_mode": "explicit",
        "explicit_source_ids": [],
    })
    assert r_explicit_empty.status_code == 201, r_explicit_empty.text
    explicit_snapshot = r_explicit_empty.json()
    assert explicit_snapshot["source_scope"]["mode"] == "explicit"
    assert explicit_snapshot["source_scope"]["sources"] == []
    assert explicit_snapshot["checksum"] != checksum
    assert any(
        diagnostic["code"] == "SOURCE_NOT_READY"
        for diagnostic in explicit_snapshot["compile_diagnostics"]
    )


def test_plan_v2_makes_coverage_stale(client_and_workspaces):
    client, ws_a, sv_a, _, _ = client_and_workspaces
    pid, pv1_id, ph1, _ = _create_plan(client, ws_a)
    _confirm_plan(client, ws_a, pid, pv1_id, ph1)
    cp_id, cv1_id, ch = _create_coverage(client, ws_a, pid, pv1_id, _coverage_items())
    _confirm_coverage(client, ws_a, cp_id, cv1_id, ch)

    r = client.post(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions")
    pv2_id = r.json()["plan_version_id"]
    pv2_hash = r.json()["content_hash"]

    client.post(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions/{pv2_id}/confirm",
                json={"expected_content_hash": pv2_hash})

    versions = client.get(f"/api/workspaces/{ws_a}/research-plans/{pid}/versions").json()
    v1 = [v for v in versions if v["plan_version_id"] == pv1_id][0]
    assert v1["status"] == "superseded", v1["status"]
    cov_versions = client.get(f"/api/workspaces/{ws_a}/coverage-plans/{cp_id}/versions").json()
    cv1 = [v for v in cov_versions if v["coverage_version_id"] == cv1_id][0]
    assert cv1["status"] in ("stale", "superseded"), cv1["status"]


def test_workspace_isolation(client_and_workspaces):
    client, ws_a, _, ws_b, _ = client_and_workspaces
    pid, pv_id, _, _ = _create_plan(client, ws_a)
    # B cannot read A's plan using B's workspace context
    r = client.get(f"/api/workspaces/{ws_b}/research-plans/{pid}")
    assert r.status_code == 404, r.text

    content = _plan_content()
    r = client.put(f"/api/workspaces/{ws_b}/research-plans/{pid}/versions/{pv_id}",
                    json={"expected_content_hash": "x", "content": content})
    assert r.status_code in (404, 409, 422), r.text


def test_error_responses_have_proper_structure(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    r = client.get(f"/api/workspaces/{ws_a}/research-plans/nonexistent")
    assert r.status_code == 404
    err = r.json()
    assert "detail" in err or "error" in err, str(err)
    body = r.text.lower()
    assert "traceback" not in body
    assert "api_key" not in body
    assert body.count("/Users/") == 0


def test_snapshot_missing_fields_returns_error(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    r = client.post(f"/api/workspaces/{ws_a}/research-input-snapshots", json={
        "plan_version_id": "nonexistent", "coverage_version_id": "nonexistent",
        "settings_version_id": "nonexistent", "source_scope_mode": "all_ready",
    })
    assert r.status_code in (404, 422), r.text


def test_banned_endpoints_not_present(client_and_workspaces):
    client, ws_a, _, _, _ = client_and_workspaces
    for path in [f"/api/workspaces/{ws_a}/run",
                 f"/api/workspaces/{ws_a}/execute",
                 f"/api/workspaces/{ws_a}/start-research"]:
        r = client.post(path)
        assert r.status_code in (404, 405, 422), f"{path}: {r.status_code}"
