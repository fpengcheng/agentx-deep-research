from __future__ import annotations

import json
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app
from open_deep_research_app.research_flow.domain.models import (
    DAGPlanDraft,
    DAGTaskDraft,
    ResearchSession,
)
from open_deep_research_app.research_flow.repository import ResearchSessionRepository
from open_deep_research_app.workspace.activity_events import (
    WorkspaceActivityEventRepository,
)


@pytest.fixture
def client_and_db(tmp_path, monkeypatch):
    db_path = tmp_path / "data" / "app.db"
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))
    app_config._settings = None
    app = create_app()
    with TestClient(app) as client:
        client.get("/api/health")
        yield client, str(db_path)


def _workspace(client: TestClient) -> str:
    response = client.post(
        "/api/workspaces",
        json={
            "title": "History Workspace",
            "slug": f"history-{uuid.uuid4().hex[:8]}",
            "settings": {},
        },
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["workspace_id"]


def test_history_includes_research_flow_and_console_lineage(client_and_db):
    client, db_path = client_and_db
    workspace_id = _workspace(client)
    now = "2026-01-01T00:00:00+00:00"
    later = "2026-01-01T00:10:00+00:00"
    settings_id = client.get(f"/api/workspaces/{workspace_id}/settings").json()[
        "active_settings_version_id"
    ]

    ResearchSessionRepository(db_path).create(
        ResearchSession(
            research_session_id="rs-history",
            workspace_id=workspace_id,
            question="How does history lineage work?",
            title="History lineage",
            status="completed",
            current_stage="completed",
            plan_id="rp-history",
            plan_version_id="pv-history",
            coverage_plan_id="cp-history",
            coverage_version_id="cv-history",
            dag_plan_draft=DAGPlanDraft(
                plan_id="dag-history",
                title="History DAG Plan",
                tasks=[
                    DAGTaskDraft(
                        task_id="T1",
                        title="Collect evidence",
                        expected_output="Evidence summary",
                        coverage_ids=["cov-history"],
                    ),
                    DAGTaskDraft(
                        task_id="T2",
                        title="Check contradictions",
                        expected_output="Contradiction notes",
                        depends_on=["T1"],
                    ),
                ],
            ),
            research_run_id="run-history",
            report_version_id="rv-history",
            coverage_plan_review_deadline_at=now,
            dag_plan_review_deadline_at=now,
            auto_confirm_coverage_plan=True,
            auto_confirm_dag_plan=True,
            created_at=now,
            completed_at=later,
        )
    )

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            """
            INSERT INTO workspace_sources (
                workspace_source_id, workspace_id, current_asset_id, title,
                source_type, source_locator_json, ingestion_status, business_status,
                document_id, chunk_count, error_code, error_message, created_at, updated_at
            ) VALUES (?, ?, NULL, ?, 'text', '{}', 'ready', 'active', 'doc-history', 3, NULL, NULL, ?, ?)
            """,
            ("src-history", workspace_id, "History Source", now, later),
        )
        conn.execute(
            """
            INSERT INTO ingestion_jobs (
                ingestion_job_id, workspace_source_id, asset_id, status, current_stage,
                progress_current, progress_total, parser_version, chunker_version,
                embedding_profile_id, idempotency_key, error_code, error_message,
                created_at, started_at, completed_at
            ) VALUES (?, ?, NULL, 'completed', 'done', 1, 1, 'parser', 'chunker', NULL, ?, NULL, NULL, ?, ?, ?)
            """,
            ("ing-history", "src-history", "idem-history", now, now, later),
        )
        conn.execute(
            """
            INSERT INTO research_plans (
                research_plan_id, workspace_id, title, status, latest_version_id,
                current_confirmed_version_id, latest_version_number, created_at, updated_at
            ) VALUES ('rp-history', ?, 'History Plan', 'active', 'pv-history', 'pv-history', 1, ?, ?)
            """,
            (workspace_id, now, later),
        )
        conn.execute(
            """
            INSERT INTO research_plan_versions (
                plan_version_id, research_plan_id, workspace_id, version_number, status,
                content_json, content_hash, generation_method, created_at, updated_at,
                confirmed_at
            ) VALUES ('pv-history', 'rp-history', ?, 1, 'confirmed', ?, 'plan-hash', 'manual', ?, ?, ?)
            """,
            (
                workspace_id,
                json.dumps({"title": "History Plan"}),
                now,
                later,
                later,
            ),
        )
        conn.execute(
            """
            INSERT INTO coverage_plans (
                coverage_plan_id, workspace_id, research_plan_id, status,
                latest_version_id, current_confirmed_version_id, latest_version_number,
                created_at, updated_at
            ) VALUES ('cp-history', ?, 'rp-history', 'active', 'cv-history', 'cv-history', 1, ?, ?)
            """,
            (workspace_id, now, later),
        )
        conn.execute(
            """
            INSERT INTO coverage_plan_versions (
                coverage_version_id, coverage_plan_id, workspace_id, research_plan_id,
                plan_version_id, version_number, status, content_hash,
                generation_method, created_at, updated_at, confirmed_at
            ) VALUES ('cv-history', 'cp-history', ?, 'rp-history', 'pv-history', 1, 'confirmed',
                      'coverage-hash', 'manual', ?, ?, ?)
            """,
            (workspace_id, now, later, later),
        )
        conn.execute(
            """
            INSERT INTO research_input_snapshots (
                snapshot_id, schema_version, compiler_version, workspace_id,
                research_plan_id, plan_version_id, plan_content_hash,
                coverage_plan_id, coverage_version_id, coverage_content_hash,
                settings_version_id, source_scope_json, research_brief_override,
                coverage_plan_override_json, coverage_dependency_order_json,
                compile_diagnostics_json, checksum, created_at
            ) VALUES ('snap-history', 'v1', 'test', ?, 'rp-history', 'pv-history', 'plan-hash',
                      'cp-history', 'cv-history', 'coverage-hash', ?, '{}', '',
                      '{}', '[]', '{}', 'snap-hash', ?)
            """,
            (workspace_id, settings_id, now),
        )
        conn.execute(
            """
            INSERT INTO research_runs (
                research_run_id, workspace_id, snapshot_id, status, outcome,
                current_attempt_number, created_at, updated_at, completed_at
            ) VALUES ('run-history', ?, 'snap-history', 'completed', 'success', 1, ?, ?, ?)
            """,
            (workspace_id, now, later, later),
        )
        conn.execute(
            """
            INSERT INTO research_attempts (
                attempt_id, research_run_id, attempt_number, status,
                created_at, started_at, finished_at
            ) VALUES ('attempt-history', 'run-history', 1, 'completed', ?, ?, ?)
            """,
            (now, now, later),
        )
        conn.execute(
            """
            INSERT INTO research_run_events (
                event_id, research_run_id, attempt_id, sequence_number,
                event_type, phase, payload_json, created_at
            ) VALUES
                ('evt-dag', 'run-history', 'attempt-history', 1,
                 'dag_planned', 'dag_plan', '{"task_count": 2}', ?),
                ('evt-task-done', 'run-history', 'attempt-history', 2,
                 'task_completed', 'research', '{"task_id": "T1", "title": "Collect evidence"}', ?),
                ('evt-task-failed', 'run-history', 'attempt-history', 3,
                 'task_failed', 'research', '{"task_id": "T2"}', ?),
                ('evt-report', 'run-history', 'attempt-history', 4,
                 'report_generated', 'report', '{"report_version_id": "rv-history"}', ?)
            """,
            (later, later, later, later),
        )
        conn.execute(
            """
            INSERT INTO report_versions (
                report_version_id, workspace_id, root_run_id, version_number,
                status, source_set_checksum, created_at, updated_at, completed_at
            ) VALUES ('rv-history', ?, 'run-history', 1, 'completed', 'source-hash', ?, ?, ?)
            """,
            (workspace_id, now, later, later),
        )
        conn.execute(
            """
            INSERT INTO research_runs (
                research_run_id, workspace_id, snapshot_id, status, outcome,
                current_attempt_number, created_at, updated_at, completed_at
            ) VALUES ('run-rerun-history', ?, 'snap-history', 'queued', NULL, 1, ?, ?, NULL)
            """,
            (workspace_id, later, later),
        )
        conn.execute(
            """
            INSERT INTO research_run_relations (
                root_run_id, parent_run_id, child_run_id, relation_type,
                target_coverage_ids_json, source_task_ids_json, rerun_reason,
                created_at
            ) VALUES ('run-history', 'run-history', 'run-rerun-history',
                      'task_rerun', '[]', '["T2"]', 'Retry failed task', ?)
            """,
            (later,),
        )
        conn.execute(
            """
            INSERT INTO verification_runs (
                verification_run_id, workspace_id, report_version_id, status,
                verifier_mode, verifier_version, source_contract_version, input_checksum,
                created_at, updated_at, completed_at
            ) VALUES ('vr-history', ?, 'rv-history', 'completed',
                      'strict_report', 'v1', 'v1', 'verify-hash', ?, ?, ?)
            """,
            (workspace_id, now, later, later),
        )
        conn.execute(
            """
            INSERT INTO conversations (
                conversation_id, workspace_id, conversation_type, title, run_id,
                report_id, status, created_at, updated_at
            ) VALUES ('conv-history', ?, 'research_preparation', 'History chat',
                      'run-history', 'rv-history', 'active', ?, ?)
            """,
            (workspace_id, now, later),
        )
        conn.execute(
            """
            INSERT INTO conversations (
                conversation_id, workspace_id, conversation_type, title,
                run_id, report_id, status, created_at, updated_at
            ) VALUES ('conv-followup-history', ?, 'report_followup', 'Report follow-up',
                      'run-history', 'rv-history', 'active', ?, ?)
            """,
            (workspace_id, later, later),
        )
        conn.execute(
            """
            INSERT INTO report_followup_contexts (
                followup_context_id, workspace_id, conversation_id,
                report_version_id, scope_checksum, status, created_at, updated_at
            ) VALUES ('fup-history', ?, 'conv-followup-history',
                      'rv-history', 'scope-hash', 'active', ?, ?)
            """,
            (workspace_id, later, later),
        )
        conn.execute(
            """
            INSERT INTO messages (
                message_id, conversation_id, role, content, citations_json,
                context_refs_json, model_metadata_json, created_at, updated_at
            ) VALUES ('msg-followup-history', 'conv-followup-history', 'user',
                      'Which citation supports the verifier boundary?',
                      '[]', '[]', '{}', ?, ?)
            """,
            (later, later),
        )

    activity_repo = WorkspaceActivityEventRepository(db_path)
    activity_repo.record(
        workspace_id=workspace_id,
        event_type="coverage_plan_edited",
        item_type="coverage",
        item_id="cv-history",
        parent_id="cp-history",
        title="Coverage v1 edited",
        status="draft",
        target_url=f"/workspaces/{workspace_id}/plans",
        metadata={
            "coverage_plan_id": "cp-history",
            "coverage_version_id": "cv-history",
            "version_number": 1,
        },
        created_at=later,
    )
    activity_repo.record(
        workspace_id=workspace_id,
        event_type="dag_plan_edited",
        item_type="research_session",
        item_id="rs-history",
        parent_id="rs-history",
        title="DAG plan edited",
        status="dag_plan_review",
        target_url=f"/workspaces/{workspace_id}/research/rs-history",
        metadata={
            "research_session_id": "rs-history",
            "dag_plan_id": "dag-history",
            "task_count": 2,
        },
        created_at=later,
    )

    response = client.get(f"/api/workspaces/{workspace_id}/ui/history")

    assert response.status_code == 200, response.text
    items = response.json()
    by_type = {item["item_type"]: item for item in items}
    assert {
        "source",
        "ingestion_job",
        "research_session",
        "research_plan",
        "coverage",
        "research_run",
        "research_task",
        "report_version",
        "verification_run",
        "followup",
        "rerun",
        "conversation",
    }.issubset(by_type)
    assert by_type["research_session"]["target_url"].endswith(
        "/research/rs-history"
    )
    assert by_type["research_session"]["metadata"]["research_run_id"] == "run-history"
    assert by_type["report_version"]["parent_id"] == "run-history"
    assert any(
        item["item_type"] == "research_run"
        and item["metadata"].get("event") == "dag_planned"
        for item in items
    )
    events = {item["metadata"].get("event") for item in items}
    assert {
        "coverage_plan_generated",
        "coverage_plan_edited",
        "dag_plan_generated",
        "dag_plan_edited",
        "targeted_rerun_started",
        "followup_context_created",
        "followup_asked",
    }.issubset(events)
    assert any(
        item["item_type"] == "research_task"
        and item["status"] in {"completed", "failed"}
        for item in items
    )
    assert any(
        item["metadata"].get("event") == "coverage_plan_auto_confirmed"
        and item["metadata"].get("confirmation_mode") == "auto"
        and item["metadata"].get("research_session_id") == "rs-history"
        for item in items
    )
    assert any(
        item["metadata"].get("event") == "dag_plan_auto_confirmed"
        and item["metadata"].get("confirmation_mode") == "auto"
        and item["metadata"].get("research_run_id") == "run-history"
        for item in items
    )
    assert by_type["followup"]["metadata"]["conversation_id"] == "conv-followup-history"
    assert by_type["followup"]["metadata"]["message_id"] == "msg-followup-history"
    assert (
        by_type["followup"]["metadata"]["question_preview"]
        == "Which citation supports the verifier boundary?"
    )
    assert by_type["rerun"]["metadata"]["relation_type"] == "task_rerun"

    control = client.get(f"/api/workspaces/{workspace_id}/ui/research-control")
    assert control.status_code == 200, control.text
    control_data = control.json()
    assert control_data["active_plan"]["research_session_id"] == "rs-history"
    assert (
        control_data["active_plan"]["research_session_question"]
        == "How does history lineage work?"
    )
    assert control_data["active_coverage"]["research_session_id"] == "rs-history"
    assert control_data["active_dag_plan"]["dag_plan_id"] == "dag-history"
    assert control_data["active_dag_plan"]["task_count"] == 2
    assert control_data["active_dag_plan"]["research_session_id"] == "rs-history"
    assert control_data["active_dag_plan"]["research_run_id"] == "run-history"
    assert control_data["active_dag_plan"]["report_version_id"] == "rv-history"
    assert control_data["dag_plan_versions"][0]["title"] == "History DAG Plan"

    runs = client.get(f"/api/workspaces/{workspace_id}/ui/research-runs")
    assert runs.status_code == 200, runs.text
    run_item = next(
        item
        for item in runs.json()["runs"]
        if item["research_run_id"] == "run-history"
    )
    assert run_item["research_session_id"] == "rs-history"
    assert run_item["research_session_question"] == "How does history lineage work?"

    reports = client.get(f"/api/workspaces/{workspace_id}/ui/report-versions")
    assert reports.status_code == 200, reports.text
    report_item = reports.json()["items"][0]
    assert report_item["research_session_id"] == "rs-history"
    assert report_item["research_session_question"] == "How does history lineage work?"

    verifications = client.get(f"/api/workspaces/{workspace_id}/ui/verifications")
    assert verifications.status_code == 200, verifications.text
    verification_item = verifications.json()["verification_runs"][0]
    assert verification_item["report_version_id"] == "rv-history"
    assert verification_item["report_status"] == "completed"
    assert verification_item["root_run_id"] == "run-history"
    assert verification_item["research_session_id"] == "rs-history"
    assert (
        verification_item["research_session_question"]
        == "How does history lineage work?"
    )

    verification_detail = client.get(
        f"/api/workspaces/{workspace_id}/ui/verifications/vr-history"
    )
    assert verification_detail.status_code == 200, verification_detail.text
    verification_run = verification_detail.json()["verification_run"]
    assert verification_run["root_run_id"] == "run-history"
    assert verification_run["research_session_id"] == "rs-history"
