"""Research Workspace product acceptance smoke.

This test exercises the question-first Research Flow through the real FastAPI
app and real text-source ingestion. External LLM/DAG execution is patched to a
deterministic local result so the smoke is repeatable without provider keys.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app
from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
    ResearchFlowOrchestrator,
)
from open_deep_research_app.research_flow.domain.models import DAGTaskDraft


def _create_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))
    app_config._settings = None
    return TestClient(create_app())


def _coverage_items() -> list[dict]:
    return [
        {
            "item_key": "architecture",
            "title": "Architecture",
            "description": "Map the Research Workspace architecture.",
            "category": "background",
            "priority": "required",
            "acceptance_criteria": ["Architecture evidence is cited"],
            "required_source_families": ["workspace"],
            "minimum_evidence_count": 1,
            "display_order": 0,
            "related_key_question_keys": ["q0"],
        },
        {
            "item_key": "verification",
            "title": "Verification",
            "description": "Explain verifier and follow-up boundaries.",
            "category": "method",
            "priority": "high",
            "acceptance_criteria": ["Verifier evidence is cited"],
            "required_source_families": ["workspace"],
            "minimum_evidence_count": 1,
            "display_order": 1,
            "related_key_question_keys": ["q0"],
        },
    ]


def _dag_tasks() -> list[DAGTaskDraft]:
    return [
        DAGTaskDraft(
            task_id="T1",
            title="Inspect workspace architecture",
            description="Use workspace sources to explain the flow.",
            expected_output="Architecture summary with citations",
            priority="high",
            coverage_ids=["architecture"],
            preferred_source_families=["workspace"],
            objective="Map the Research Flow architecture.",
        ),
        DAGTaskDraft(
            task_id="T2",
            title="Inspect verification boundary",
            description="Use report evidence to explain verifier boundaries.",
            depends_on=["T1"],
            expected_output="Verifier boundary summary with citations",
            priority="medium",
            coverage_ids=["verification"],
            preferred_source_families=["workspace"],
            objective="Check verifier and follow-up source scope.",
        ),
    ]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _complete_run(db_path: str, run_id: str) -> str:
    now = _now_iso()
    with sqlite3.connect(db_path) as conn:
        attempt_id = conn.execute(
            "SELECT current_attempt_id FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'completed', outcome = 'complete',
                completed_at = ?, updated_at = ?
            WHERE research_run_id = ?
            """,
            (now, now, run_id),
        )
        conn.execute(
            "UPDATE research_attempts SET status = 'completed', finished_at = ? WHERE attempt_id = ?",
            (now, attempt_id),
        )
        conn.execute(
            """
            INSERT INTO research_run_events (
                event_id, research_run_id, attempt_id, sequence_number,
                event_type, phase, payload_json, created_at
            ) VALUES (?, ?, ?, 1, 'task_completed', 'execution', ?, ?)
            """,
            (
                f"evt-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                json.dumps({"task_id": "T1", "title": "Inspect workspace architecture"}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO research_run_artifacts (
                artifact_id, research_run_id, attempt_id, artifact_type,
                content_json, created_at
            ) VALUES (?, ?, ?, 'coverage_trace', ?, ?)
            """,
            (
                f"art-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                json.dumps(
                    {
                        "items": [
                            {
                                "coverage_item_id": "ci-architecture",
                                "item_key": "architecture",
                                "title": "Architecture",
                                "status": "covered",
                                "evidence_count": 2,
                            },
                            {
                                "coverage_item_id": "ci-verification",
                                "item_key": "verification",
                                "title": "Verification",
                                "status": "covered",
                                "evidence_count": 1,
                            },
                        ],
                        "dependency_graph": {},
                    }
                ),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO research_run_artifacts (
                artifact_id, research_run_id, attempt_id, artifact_type,
                content_json, created_at
            ) VALUES (?, ?, ?, 'dag_plan', ?, ?)
            """,
            (
                f"art-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                json.dumps(
                    {
                        "tasks": [
                            {"task_id": "T1", "status": "SUCCESS", "coverage_ids": ["architecture"]},
                            {"task_id": "T2", "status": "SUCCESS", "coverage_ids": ["verification"]},
                        ]
                    }
                ),
                now,
            ),
        )
    return attempt_id


def _materialize_completed_report(db_path: str, report_version_id: str) -> None:
    now = _now_iso()
    final_report_id = f"rva-{uuid.uuid4().hex}"
    citation_map_id = f"rva-{uuid.uuid4().hex}"
    coverage_id = f"rva-{uuid.uuid4().hex}"
    evidence_id = f"rva-{uuid.uuid4().hex}"
    with sqlite3.connect(db_path) as conn:
        rv = conn.execute(
            "SELECT root_run_id FROM report_versions WHERE report_version_id = ?",
            (report_version_id,),
        ).fetchone()
        assert rv is not None
        root_run_id = rv[0]
        artifacts = [
            (
                final_report_id,
                "final_report",
                "# Research Workspace Acceptance\n\nThe flow is workspace grounded [1].",
                None,
            ),
            (
                citation_map_id,
                "citation_map",
                None,
                {
                    "citation_count": 1,
                    "parent_citation_count": 1,
                    "child_citation_count": 0,
                    "citations": [
                        {
                            "marker": "[1]",
                            "global_ref": "E1",
                            "source_title": "Workspace Grounding Source",
                        }
                    ],
                },
            ),
            (
                coverage_id,
                "composite_coverage",
                None,
                {
                    "root_run_id": root_run_id,
                    "items": [
                        {
                            "coverage_item_id": "ci-architecture",
                            "item_key": "architecture",
                            "title": "Architecture",
                            "status": "covered",
                            "evidence_count": 2,
                        },
                        {
                            "coverage_item_id": "ci-verification",
                            "item_key": "verification",
                            "title": "Verification",
                            "status": "covered",
                            "evidence_count": 1,
                        },
                    ],
                    "coverage_summary": {
                        "total": 2,
                        "covered": 2,
                        "weak": 0,
                        "missing": 0,
                        "pending": 0,
                        "coverage_ratio": 1.0,
                    },
                },
            ),
            (
                evidence_id,
                "evidence_index",
                None,
                {
                    "root_run_id": root_run_id,
                    "entries": [
                        {
                            "global_ref": "E1",
                            "chunk_id": "chunk-1",
                            "document_id": "doc-1",
                            "title": "Workspace Grounding Source",
                            "search_provider": "workspace",
                            "is_external_source": False,
                        }
                    ],
                },
            ),
        ]
        for artifact_id, artifact_type, content_text, content_json in artifacts:
            conn.execute(
                """
                INSERT INTO report_version_artifacts (
                    artifact_id, report_version_id, artifact_type,
                    content_text, content_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    artifact_id,
                    report_version_id,
                    artifact_type,
                    content_text,
                    json.dumps(content_json) if content_json is not None else None,
                    now,
                ),
            )
        conn.execute(
            """
            UPDATE report_versions
            SET status = 'completed', final_report_artifact_id = ?,
                citation_map_artifact_id = ?, composite_coverage_artifact_id = ?,
                evidence_index_artifact_id = ?, completed_at = ?, updated_at = ?
            WHERE report_version_id = ?
            """,
            (
                final_report_id,
                citation_map_id,
                coverage_id,
                evidence_id,
                now,
                now,
                report_version_id,
            ),
        )


def test_research_workspace_question_first_acceptance_smoke(tmp_path: Path, monkeypatch):
    with _create_client(tmp_path, monkeypatch) as client:
        client.get("/api/health")
        workspace = client.post(
            "/api/workspaces",
            json={
                "title": "Acceptance Workspace",
                "slug": f"acceptance-{uuid.uuid4().hex[:8]}",
                "settings": {},
            },
        )
        assert workspace.status_code == 200, workspace.text
        workspace_id = workspace.json()["workspace_id"]

        source = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Workspace Grounding Source",
                "text": (
                    "AgentX Research Workspace uses ready workspace sources, "
                    "coverage review, DAG review, report citations, strict report "
                    "follow-up, and verifier-lite evidence checks."
                ),
            },
        )
        assert source.status_code == 200, source.text
        source_body = source.json()
        assert source_body["source"]["ingestion_status"] == "ready"
        assert source_body["source"]["chunk_count"] > 0

        source_library = client.get(f"/api/workspaces/{workspace_id}/ui/sources")
        assert source_library.status_code == 200, source_library.text
        assert source_library.json()["totals"]["ready_sources"] == 1

        with patch(
            "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
            return_value=_coverage_items(),
        ):
            started = client.post(
                f"/api/workspaces/{workspace_id}/research-sessions",
                json={
                    "question": "How does the Research Workspace stay grounded?",
                    "source_scope_mode": "all_ready",
                    "allow_external_search": False,
                },
            )
        assert started.status_code == 200, started.text
        session_id = started.json()["research_session_id"]

        detail = client.get(f"/api/workspaces/{workspace_id}/research-sessions/{session_id}")
        assert detail.status_code == 200, detail.text
        session = detail.json()
        assert session["status"] == "coverage_plan_review"
        assert session["review"]["type"] == "coverage_plan"
        assert session["review"]["deadline_at"]
        assert session["allow_external_search"] is False
        assert len(session["coverage_plan"]["items"]) == 2

        edited_items = session["coverage_plan"]["items"]
        edited_items[0]["title"] = "Grounded Architecture"
        saved = client.patch(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan",
            json={"items": edited_items},
        )
        assert saved.status_code == 200, saved.text

        with patch(
            "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
            return_value=_dag_tasks(),
        ):
            confirmed = client.post(
                f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan/confirm"
            )
        assert confirmed.status_code == 200, confirmed.text

        dag_detail = client.get(f"/api/workspaces/{workspace_id}/research-sessions/{session_id}").json()
        assert dag_detail["status"] == "dag_plan_review"
        assert dag_detail["review"]["type"] == "dag_plan"
        assert len(dag_detail["dag_plan"]["tasks"]) == 2

        edited_tasks = dag_detail["dag_plan"]["tasks"]
        edited_tasks[0]["expected_output"] = "Grounded architecture summary with citation refs"
        saved_dag = client.patch(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/dag-plan",
            json={"tasks": edited_tasks},
        )
        assert saved_dag.status_code == 200, saved_dag.text

        run_started = client.post(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/dag-plan/confirm"
        )
        assert run_started.status_code == 200, run_started.text

        running = client.get(f"/api/workspaces/{workspace_id}/research-sessions/{session_id}").json()
        assert running["status"] == "research_running"
        assert running["research_run_id"]
        db_path = os.environ["AGENTX_APP_DB_PATH"]
        with sqlite3.connect(db_path) as conn:
            snapshot_policy = json.loads(
                conn.execute(
                    "SELECT source_policy_json FROM research_input_snapshots WHERE snapshot_id = ?",
                    (running["snapshot_id"],),
                ).fetchone()[0]
            )
        assert snapshot_policy["retrieval_mode"] == "workspace_only"
        assert snapshot_policy["allow_external_search"] is False

        _complete_run(db_path, running["research_run_id"])
        orchestrator = ResearchFlowOrchestrator(db_path)
        assert orchestrator.process_completed_runs() == 1

        report_generating = client.get(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}"
        ).json()
        assert report_generating["status"] == "report_generating"
        report_version_id = report_generating["report_version_id"]
        assert report_version_id

        _materialize_completed_report(db_path, report_version_id)
        assert orchestrator.process_completed_reports() == 1

        processing = client.get(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}"
        ).json()
        assert processing["status"] == "report_processing"
        assert processing["report_detail"]["final_report"].startswith(
            "# Research Workspace Acceptance"
        )
        assert processing["report_detail"]["citation_map"]["citation_count"] == 1
        assert processing["report_detail"]["coverage_summary"]["covered"] == 2

        report_list = client.get(f"/api/workspaces/{workspace_id}/ui/report-versions")
        assert report_list.status_code == 200, report_list.text
        assert report_list.json()["items"][0]["research_session_id"] == session_id

        run_list = client.get(f"/api/workspaces/{workspace_id}/ui/research-runs")
        assert run_list.status_code == 200, run_list.text
        run_item = next(
            item for item in run_list.json()["runs"]
            if item["research_run_id"] == running["research_run_id"]
        )
        assert run_item["research_session_id"] == session_id

        report_detail = client.get(
            f"/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}"
        )
        assert report_detail.status_code == 200, report_detail.text
        assert report_detail.json()["evidence_summary"]["total"] == 1

        followup_conversation = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={
                "title": "Report follow-up",
                "conversation_type": "report_followup",
            },
        )
        assert followup_conversation.status_code == 200, followup_conversation.text
        followup_context = client.post(
            f"/api/workspaces/{workspace_id}/report-versions/{report_version_id}/follow-up-conversations",
            json={
                "conversation_id": followup_conversation.json()["conversation_id"],
                "scope_mode": "strict_report",
                "allow_workspace_latest": False,
                "allow_external_search": False,
            },
        )
        assert followup_context.status_code == 201, followup_context.text
        followup_body = followup_context.json()
        assert followup_body["scope_mode"] == "strict_report"
        assert followup_body["allow_workspace_latest"] is False
        assert followup_body["allow_external_search"] is False

        report_detail_after_followup = client.get(
            f"/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}"
        )
        assert report_detail_after_followup.status_code == 200
        assert report_detail_after_followup.json()["followup_contexts"][0]["scope_mode"] == "strict_report"

        followup_message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{followup_conversation.json()['conversation_id']}/messages",
            json={
                "role": "user",
                "content": "Which citation supports the strict report boundary?",
                "context_refs": [],
            },
        )
        assert followup_message.status_code == 200, followup_message.text
        assert followup_message.json()["role"] == "user"

        verification = client.post(
            f"/api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications",
            json={"verifier_mode": "deterministic_lite"},
        )
        assert verification.status_code == 202, verification.text
        verification_id = verification.json()["verification_run_id"]

        verification_list = client.get(f"/api/workspaces/{workspace_id}/ui/verifications")
        assert verification_list.status_code == 200, verification_list.text
        verification_item = next(
            item for item in verification_list.json()["verification_runs"]
            if item["verification_run_id"] == verification_id
        )
        assert verification_item["research_session_id"] == session_id
        assert verification_item["report_version_id"] == report_version_id

        history = client.get(f"/api/workspaces/{workspace_id}/ui/history?limit=100")
        assert history.status_code == 200, history.text
        history_items = history.json()
        history_events = {item["metadata"].get("event") for item in history_items}
        assert any(item["item_type"] == "source" for item in history_items)
        assert any(
            item["item_type"] == "ingestion_job" and item["status"] == "completed"
            for item in history_items
        )
        assert any(
            item["item_type"] == "research_session" and item["item_id"] == session_id
            for item in history_items
        )
        assert "coverage_plan_generated" in history_events
        assert "coverage_plan_edited" in history_events
        assert "dag_plan_edited" in history_events
        assert "followup_context_created" in history_events
        assert "followup_asked" in history_events
        assert any(
            item["metadata"].get("event") == "followup_asked"
            and item["metadata"].get("question_preview")
            == "Which citation supports the strict report boundary?"
            for item in history_items
        )
        assert any(
            item["item_type"] == "report_version" and item["item_id"] == report_version_id
            for item in history_items
        )
        assert any(
            item["item_type"] == "verification_run" and item["item_id"] == verification_id
            for item in history_items
        )
