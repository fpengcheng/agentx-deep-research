"""Tests for Research Flow API."""

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from open_deep_research.coverage.schemas import (
    CoverageItem as CoreCoverageItem,
)
from open_deep_research.coverage.schemas import (
    CoveragePlan as CoreCoveragePlan,
)
from open_deep_research.coverage.schemas import (
    CoveragePriority as CoreCoveragePriority,
)
from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app
from open_deep_research_app.research_control.domain.enums import CoveragePriority
from open_deep_research_app.research_control.domain.models import (
    KeyResearchQuestion,
    ResearchPlanContent,
)
from open_deep_research_app.research_flow.application.research_flow_service import (
    ResearchFlowService,
)
from open_deep_research_app.research_flow.domain.models import CreateSessionRequest


def _create_client() -> TestClient:
    app_config._settings = None
    app = create_app()
    return TestClient(app)


@pytest.fixture
def client_and_ws(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))
    app_config._settings = None
    app = create_app()
    with TestClient(app) as client:
        client.get("/api/health")
        r = client.post(
            "/api/workspaces",
            json={"title": "WS Test", "slug": f"ws-{uuid.uuid4().hex[:8]}", "settings": {}},
        )
        assert r.status_code == 200, r.text
        ws_id = r.json()["workspace_id"]
        yield client, ws_id


def _fake_coverage_items():
    return [
        {
            "item_key": "cov_0",
            "title": "Core concept",
            "description": "Research core concepts",
            "category": "background",
            "priority": "required",
            "acceptance_criteria": ["Evidence found"],
            "required_source_families": ["web"],
            "minimum_evidence_count": 1,
            "display_order": 0,
            "related_key_question_keys": ["q0"],
        },
        {
            "item_key": "cov_1",
            "title": "Comparison",
            "description": "Compare approaches",
            "category": "comparison",
            "priority": "high",
            "acceptance_criteria": ["Multiple perspectives"],
            "required_source_families": ["web"],
            "minimum_evidence_count": 1,
            "display_order": 1,
            "related_key_question_keys": ["q0"],
        },
    ]


def _fake_plan_content() -> ResearchPlanContent:
    return ResearchPlanContent(
        title="A2A and MCP protocol comparison",
        research_question="What is A2A protocol?",
        objective="Compare A2A and MCP across purpose, differences, connections, and practical problems addressed.",
        key_questions=[
            KeyResearchQuestion(
                key="a2a_definition",
                question="What is A2A and what problem does it address?",
                priority=CoveragePriority.required,
            ),
            KeyResearchQuestion(
                key="mcp_comparison",
                question="How does A2A differ from and connect to MCP?",
                priority=CoveragePriority.high,
            ),
        ],
    )


def _fake_core_coverage_plan() -> CoreCoveragePlan:
    return CoreCoveragePlan(
        plan_id="core_cov_test",
        research_brief="Research brief for A2A and MCP comparison.",
        planning_rationale="Core AgentX coverage planner test output.",
        coverage_items=[
            CoreCoverageItem(
                coverage_id="COV_001",
                semantic_key="a2a_definition",
                title="A2A definition",
                description="Explain what A2A is and what problem it addresses.",
                category="background",
                priority=CoreCoveragePriority.HIGH,
                is_required=True,
                expected_evidence_type="factual_summary",
                required_source_families=["web"],
                acceptance_criteria=["A2A purpose is explained"],
                minimum_evidence_count=2,
            ),
            CoreCoverageItem(
                coverage_id="COV_002",
                semantic_key="mcp_comparison",
                title="A2A and MCP comparison",
                description="Compare A2A and MCP differences, connections, and boundaries.",
                category="comparison",
                priority=CoreCoveragePriority.HIGH,
                expected_evidence_type="comparative_evidence",
                required_source_families=["web"],
                acceptance_criteria=["Differences and connections are both covered"],
                minimum_evidence_count=2,
            ),
        ],
    )


async def _fake_write_research_brief(*args, **kwargs):
    return SimpleNamespace(
        update={"research_brief": "Research brief for A2A and MCP comparison."}
    )


async def _fake_generate_core_coverage_plan(*args, **kwargs):
    return _fake_core_coverage_plan()


@pytest.fixture(autouse=True)
def _mock_agentx_planning_for_research_flow_tests():
    with patch(
        "open_deep_research.deep_researcher.write_research_brief",
        side_effect=_fake_write_research_brief,
    ), patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_core_coverage_plan",
        side_effect=_fake_generate_core_coverage_plan,
    ):
        yield


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def test_create_session(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research.deep_researcher.write_research_brief",
        side_effect=_fake_write_research_brief,
    ) as brief_mock, patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_core_coverage_plan",
        side_effect=_fake_generate_core_coverage_plan,
    ) as coverage_mock:
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "What is A2A protocol?"},
        )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "coverage_plan_review"
    assert data["current_stage"] == "coverage_plan_review"
    sid = data["research_session_id"]

    r2 = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}")
    assert r2.status_code == 200, r2.text
    session = r2.json()
    assert session["question"] == "What is A2A protocol?"
    assert session["status"] == "coverage_plan_review"
    assert session["coverage_plan"] is not None
    assert session["coverage_plan"]["generation_method"] == "llm_draft"
    assert session["coverage_plan"]["generation_metadata"]["source"] == "agentx_core_coverage_planner"
    assert session["coverage_plan"]["generation_metadata"]["llm_called"] is True
    assert len(session["coverage_plan"]["items"]) == 2
    brief_mock.assert_called_once()
    coverage_mock.assert_called_once()
    assert coverage_mock.call_args.kwargs["research_brief"] == "Research brief for A2A and MCP comparison."
    assert session["review"] is not None
    assert session["review"]["type"] == "coverage_plan"
    assert session["review"]["deadline_at"] is not None
    assert isinstance(session["review"]["remaining_seconds"], int)
    assert session["events"][0]["event_type"] in {
        "coverage_plan_generated",
        "research_session_created",
    }


def test_coverage_generation_failure_is_visible_and_retryable(client_and_ws):
    client, ws_id = client_and_ws

    async def fail_write_research_brief(*args, **kwargs):
        raise RuntimeError("research brief writer unavailable")

    with patch(
        "open_deep_research.deep_researcher.write_research_brief",
        side_effect=fail_write_research_brief,
    ):
        response = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Coverage failure should not be hidden"},
        )

    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "COVERAGE_PLAN_GENERATION_FAILED"

    with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
        row = conn.execute(
            """
            SELECT status, current_stage, failed_stage, error_code, error_message, retryable
            FROM research_sessions
            WHERE workspace_id = ? AND question = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (ws_id, "Coverage failure should not be hidden"),
        ).fetchone()

    assert row is not None
    assert row[0] == "failed"
    assert row[1] == "coverage_plan_generating"
    assert row[2] == "coverage_plan_generating"
    assert row[3] == "COVERAGE_PLAN_GENERATION_FAILED"
    assert "research brief writer unavailable" in row[4]
    assert row[5] == 1


def test_research_flow_service_handles_user_actions(client_and_ws):
    _client, ws_id = client_and_ws
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    service = ResearchFlowService(db_path)

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        session = service.create_session(
            ws_id,
            CreateSessionRequest(question="Service-owned research flow"),
        )

    assert session.status == "coverage_plan_review"
    detail = service.get_session_read_model(ws_id, session.research_session_id)
    assert detail["question"] == "Service-owned research flow"
    assert detail["coverage_plan"] is not None
    assert service.list_sessions(ws_id)[0]["research_session_id"] == session.research_session_id


def test_workspace_isolation(client_and_ws):
    client, ws_a = client_and_ws

    r = client.post(
        "/api/workspaces",
        json={"title": "WS B", "slug": f"ws-b-{uuid.uuid4().hex[:8]}", "settings": {}},
    )
    ws_b = r.json()["workspace_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_a}/research-sessions",
            json={"question": "Question A"},
        )
    assert r.status_code == 200
    sid_a = r.json()["research_session_id"]

    r2 = client.get(f"/api/workspaces/{ws_b}/research-sessions/{sid_a}")
    assert r2.status_code == 404


def test_active_session_limit(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "First question"},
        )
    assert r.status_code == 200

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Second question"},
        )
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "ACTIVE_SESSION_EXISTS"


def test_update_coverage_plan(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Test question"},
        )
    sid = r.json()["research_session_id"]

    updated_items = _fake_coverage_items()
    updated_items[0]["title"] = "Updated title"
    r2 = client.patch(
        f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan",
        json={"items": updated_items},
    )
    assert r2.status_code == 200, r2.text

    r3 = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}")
    items = r3.json()["coverage_plan"]["items"]
    assert items[0]["title"] == "Updated title"


def test_confirm_coverage_plan_transitions_to_dag(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Test question"},
        )
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.engine_generate_dag",
        create=True,
    ):
        with patch(
            "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
            return_value=[],
        ):
            r2 = client.post(
                f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
            )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "dag_plan_review"


def test_retry_coverage_confirm_failure_confirms_repaired_coverage(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post(
        f"/api/workspaces/{ws_id}/research-sessions",
        json={"question": "Retry coverage confirmation"},
    )
    assert r.status_code == 200, r.text
    created = r.json()
    sid = created["research_session_id"]
    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}")
    assert detail.status_code == 200, detail.text
    coverage_version_id = detail.json()["coverage_plan"]["coverage_version_id"]

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE coverage_items
            SET acceptance_criteria_json = '[]'
            WHERE coverage_version_id = ?
            """,
            (coverage_version_id,),
        )
        conn.execute(
            """
            UPDATE research_sessions
            SET status = 'failed',
                current_stage = 'coverage_plan_confirming',
                failed_stage = 'coverage_plan_confirming',
                error_code = 'COVERAGE_CONFIRM_FAILED',
                error_message = 'Coverage validation failed.',
                retryable = 1
            WHERE research_session_id = ?
            """,
            (sid,),
        )

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        retry = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/retry")

    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "dag_plan_review"

    with sqlite3.connect(db_path) as conn:
        version_status, criteria_json = conn.execute(
            """
            SELECT v.status, i.acceptance_criteria_json
            FROM coverage_plan_versions v
            JOIN coverage_items i ON i.coverage_version_id = v.coverage_version_id
            WHERE v.coverage_version_id = ?
            ORDER BY i.display_order
            LIMIT 1
            """,
            (coverage_version_id,),
        ).fetchone()

    assert version_status == "confirmed"
    assert json.loads(criteria_json)


def test_research_flow_dag_adapter_passes_configurable(client_and_ws, monkeypatch):
    from open_deep_research.configuration import Configuration
    from open_deep_research.dag.task_schema import (
        DAGPlan,
        DAGTaskPlan,
        TaskExpectedOutput,
    )
    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )
    from open_deep_research_app.research_flow.repository import ResearchSessionRepository

    client, ws_id = client_and_ws
    seen = {}

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Adapter signature check"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    async def fake_generate_dag_plan(**kwargs):
        seen.update(kwargs)
        return DAGPlan(
            plan_id="dag_test",
            user_goal="Adapter signature check",
            planning_rationale="Exercise adapter call.",
            tasks=[
                DAGTaskPlan(
                    task_id="T1",
                    title="Compare protocols",
                    task_type="research",
                    objective="Compare A2A and MCP.",
                    query="A2A MCP comparison",
                    dependencies=[],
                    dependency_reason="root",
                    expected_output=TaskExpectedOutput(summary="Comparison"),
                    priority="high",
                    coverage_ids=["cov_0"],
                    preferred_source_families=["web"],
                )
            ],
        )

    monkeypatch.setattr(
        "open_deep_research.dag.planner.generate_dag_plan",
        fake_generate_dag_plan,
    )

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    session = ResearchSessionRepository(db_path).get(sid)
    assert session is not None
    tasks = ResearchFlowOrchestrator(db_path)._generate_dag_tasks_with_llm(session, [])

    assert tasks[0].task_id == "T1"
    assert isinstance(seen["configurable"], Configuration)
    assert seen["config"]["configurable"]["research_model"] == "deepseek:deepseek-v4-flash"


def test_update_dag_plan_preserves_non_editable_graph_fields(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Constrain DAG edits"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    original_tasks = [
        {
            "task_id": "T1",
            "title": "Original title",
            "description": "Original description",
            "task_type": "research",
            "depends_on": ["T0"],
            "expected_output": "Original output",
            "priority": "medium",
            "coverage_ids": ["cov_0"],
            "preferred_source_families": ["official_doc"],
            "objective": "Original objective",
        }
    ]
    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=original_tasks,
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
        )
    assert r2.status_code == 200, r2.text

    patch_response = client.patch(
        f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan",
        json={
            "tasks": [
                {
                    "task_id": "T1",
                    "title": "Updated title",
                    "description": "Updated description",
                    "expected_output": "Updated output",
                    "priority": "high",
                    "task_type": "unsupported",
                    "depends_on": ["T9"],
                    "coverage_ids": ["cov_9"],
                    "preferred_source_families": ["web"],
                    "objective": "Mutated objective",
                },
                {
                    "task_id": "T2",
                    "title": "Should not be inserted",
                    "description": "Unknown task",
                },
            ]
        },
    )
    assert patch_response.status_code == 200, patch_response.text

    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    tasks = detail["dag_plan"]["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["title"] == "Updated title"
    assert tasks[0]["description"] == "Updated description"
    assert tasks[0]["expected_output"] == "Updated output"
    assert tasks[0]["priority"] == "high"
    assert tasks[0]["task_type"] == "research"
    assert tasks[0]["depends_on"] == ["T0"]
    assert tasks[0]["coverage_ids"] == ["cov_0"]
    assert tasks[0]["preferred_source_families"] == ["official_doc"]
    assert tasks[0]["objective"] == "Original objective"


def test_confirm_dag_plan_validation_failure_reports_concrete_errors(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Validate malformed DAG"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
        )
    assert r2.status_code == 200, r2.text

    invalid_dag = {
        "plan_id": "dag-invalid",
        "title": "Invalid DAG",
        "tasks": [
            {
                "task_id": "T1",
                "title": "Missing output",
                "description": "No expected output",
                "task_type": "research",
                "depends_on": [],
                "expected_output": " ",
                "priority": "medium",
                "coverage_ids": ["cov_0"],
                "preferred_source_families": ["web"],
                "objective": "Find evidence",
            },
            {
                "task_id": "T1",
                "title": "Duplicate id",
                "description": "Duplicate task id",
                "task_type": "research",
                "depends_on": [],
                "expected_output": "Evidence summary",
                "priority": "medium",
                "coverage_ids": ["cov_1"],
                "preferred_source_families": ["web"],
                "objective": "Compare evidence",
            },
            {
                "task_id": "T2",
                "title": "Missing dependency",
                "description": "Dependency points nowhere",
                "task_type": "research",
                "depends_on": ["T9"],
                "expected_output": "Dependency checked",
                "priority": "medium",
                "coverage_ids": ["cov_1"],
                "preferred_source_families": ["web"],
                "objective": "Check dependency",
            },
        ],
    }
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE research_sessions SET dag_plan_draft_json = ? WHERE research_session_id = ?",
            (json.dumps(invalid_dag), sid),
        )

    confirm = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")
    assert confirm.status_code == 422, confirm.text
    error = confirm.json()["error"]
    assert error["code"] == "DAG_PLAN_VALIDATION_FAILED"
    assert "Task T1 missing expected_output" in error["message"]
    assert "duplicate task_id T1" in error["message"]
    assert "Task T2 depends_on missing task T9" in error["message"]

    failed = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert failed["status"] == "failed"
    assert failed["current_stage"] == "dag_plan_confirming"
    assert failed["failed_stage"] == "dag_plan_confirming"
    assert failed["error_code"] == "DAG_PLAN_VALIDATION_FAILED"
    assert "missing expected_output" in failed["error_message"]
    assert failed["retryable"] is True

    retry = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/retry")
    assert retry.status_code == 422, retry.text
    assert retry.json()["error"]["code"] == "DAG_PLAN_VALIDATION_FAILED"


def test_expired_dag_auto_confirm_validation_failure_is_visible(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Auto confirm invalid DAG"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
        )
    assert r2.status_code == 200, r2.text

    invalid_dag = {
        "plan_id": "dag-auto-invalid",
        "title": "Invalid auto DAG",
        "tasks": [
            {
                "task_id": "T1",
                "title": "Missing output",
                "description": "No expected output",
                "task_type": "research",
                "depends_on": ["T404"],
                "expected_output": "",
                "priority": "medium",
                "coverage_ids": ["cov_0"],
                "preferred_source_families": ["web"],
                "objective": "Find evidence",
            },
        ],
    }
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET dag_plan_draft_json = ?, dag_plan_review_deadline_at = ?
            WHERE research_session_id = ?
            """,
            (json.dumps(invalid_dag), past, sid),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    assert ResearchFlowOrchestrator(db_path).process_expired_dag_reviews() == 0

    failed = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert failed["status"] == "failed"
    assert failed["failed_stage"] == "dag_plan_confirming"
    assert failed["error_code"] == "DAG_PLAN_VALIDATION_FAILED"
    assert "missing expected_output" in failed["error_message"]
    assert "depends_on missing task T404" in failed["error_message"]
    assert failed["retryable"] is True

    assert ResearchFlowOrchestrator(db_path).process_expired_dag_reviews() == 0


def test_retry_dag_generation_failure_regenerates_dag_plan(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Retry DAG generation"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    orch = ResearchFlowOrchestrator(db_path)
    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        side_effect=RuntimeError("planner timeout"),
    ):
        with pytest.raises(RuntimeError):
            orch.confirm_coverage_plan(orch._repo.get(sid))

    failed = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert failed["status"] == "failed"
    assert failed["failed_stage"] == "dag_plan_generating"

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        retry = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/retry")

    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "dag_plan_review"


def test_dag_llm_generation_failure_is_visible_and_retryable(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        response = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "DAG generation failure should not be hidden"},
        )
    assert response.status_code == 200, response.text
    sid = response.json()["research_session_id"]

    with patch(
        "open_deep_research.dag.planner.generate_dag_plan",
        side_effect=RuntimeError("dag planner unavailable"),
    ):
        confirm = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
        )

    assert confirm.status_code == 502, confirm.text
    assert confirm.json()["error"]["code"] == "DAG_PLAN_GENERATION_FAILED"

    failed = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert failed["status"] == "failed"
    assert failed["current_stage"] == "dag_plan_generating"
    assert failed["failed_stage"] == "dag_plan_generating"
    assert failed["error_code"] == "DAG_PLAN_GENERATION_FAILED"
    assert "dag planner unavailable" in failed["error_message"]
    assert failed["retryable"] is True


def test_reopen_coverage_after_dag_generation_failure_creates_editable_draft(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Back to coverage after DAG failure"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    before_confirm = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    original_coverage_version_id = before_confirm["coverage_plan"]["coverage_version_id"]

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    orch = ResearchFlowOrchestrator(db_path)
    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        side_effect=RuntimeError("planner timeout"),
    ):
        with pytest.raises(RuntimeError):
            orch.confirm_coverage_plan(orch._repo.get(sid))

    reopened = client.post(
        f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/reopen"
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "coverage_plan_review"
    assert reopened.json()["coverage_version_id"] != original_coverage_version_id

    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    items = session["coverage_plan"]["items"]
    items[0]["title"] = "Editable again"
    updated = client.patch(
        f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan",
        json={"items": items},
    )
    assert updated.status_code == 200, updated.text


def test_retry_research_run_failure_requeues_existing_run(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Retry failed run"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm")
    client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")

    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    run_id = session["research_run_id"]
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'failed', updated_at = ?
            WHERE research_run_id = ?
            """,
            (now, run_id),
        )
        conn.execute(
            """
            UPDATE research_sessions
            SET status = ?, current_stage = ?, failed_stage = ?,
                error_code = ?, error_message = ?, retryable = 1, updated_at = ?
            WHERE research_session_id = ?
            """,
            (
                "failed",
                "research_running",
                "research_running",
                "RUN_FAILED",
                "Research run failed",
                now,
                sid,
            ),
        )

    retry = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/retry")
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "research_running"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT status, current_attempt_number FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()
    assert row == ("queued", 2)


def test_retry_report_generation_failure_requeues_report_version(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Retry failed report"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm")
    client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")

    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    run_id = session["research_run_id"]
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        attempt_id = conn.execute(
            "SELECT current_attempt_id FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'completed', outcome = 'complete', completed_at = ?, updated_at = ?
            WHERE research_run_id = ?
            """,
            (now, now, run_id),
        )
        conn.execute(
            """
            UPDATE research_attempts
            SET status = 'completed', finished_at = ?
            WHERE attempt_id = ?
            """,
            (now, attempt_id),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    assert ResearchFlowOrchestrator(db_path).process_completed_runs() == 1
    report_session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    report_version_id = report_session["report_version_id"]

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE report_versions
            SET status = 'failed', error_code = 'REPORT_GENERATION_FAILED',
                error_message = 'writer failed', updated_at = ?
            WHERE report_version_id = ?
            """,
            (now, report_version_id),
        )
        conn.execute(
            """
            UPDATE research_sessions
            SET status = ?, current_stage = ?, failed_stage = ?,
                error_code = ?, error_message = ?, retryable = 1, updated_at = ?
            WHERE research_session_id = ?
            """,
            (
                "failed",
                "report_generating",
                "report_generating",
                "REPORT_GENERATION_FAILED",
                "writer failed",
                now,
                sid,
            ),
        )

    retry = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/retry")
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "report_generating"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT status, error_code, error_message FROM report_versions WHERE report_version_id = ?",
            (report_version_id,),
        ).fetchone()
    assert row == ("completed", None, None)


def test_confirm_dag_plan_starts_run_without_http_self_call(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Test direct run start"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm"
        )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "dag_plan_review"

    r3 = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")

    assert r3.status_code == 200, r3.text
    assert r3.json()["status"] == "research_running"
    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert session["snapshot_id"]
    assert session["research_run_id"]
    run = client.get(
        f"/api/workspaces/{ws_id}/research-runs/{session['research_run_id']}"
    )
    assert run.status_code == 200, run.text
    assert run.json()["snapshot_id"] == session["snapshot_id"]


def test_research_flow_snapshot_source_policy_prevents_implicit_external_search(client_and_ws):
    client, ws_id = client_and_ws

    def start_and_confirm(workspace_id: str, payload: dict) -> dict:
        with patch(
            "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
            return_value=_fake_coverage_items(),
        ):
            response = client.post(
                f"/api/workspaces/{workspace_id}/research-sessions",
                json=payload,
            )
        assert response.status_code == 200, response.text
        session_id = response.json()["research_session_id"]

        with patch(
            "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
            return_value=[],
        ):
            coverage = client.post(
                f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan/confirm"
            )
        assert coverage.status_code == 200, coverage.text

        dag = client.post(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}/dag-plan/confirm"
        )
        assert dag.status_code == 200, dag.text
        return client.get(
            f"/api/workspaces/{workspace_id}/research-sessions/{session_id}"
        ).json()

    default_session = start_and_confirm(
        ws_id,
        {
            "question": "Default workspace-only research",
            "source_scope_mode": "all_ready",
        },
    )

    second_ws = client.post(
        "/api/workspaces",
        json={
            "title": "External Policy WS",
            "slug": f"external-{uuid.uuid4().hex[:8]}",
            "settings": {},
        },
    ).json()["workspace_id"]
    external_session = start_and_confirm(
        second_ws,
        {
            "question": "External opt-in research",
            "source_scope_mode": "external_allowed",
        },
    )

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        default_policy = json.loads(conn.execute(
            "SELECT source_policy_json FROM research_input_snapshots WHERE snapshot_id = ?",
            (default_session["snapshot_id"],),
        ).fetchone()[0])
        external_policy = json.loads(conn.execute(
            "SELECT source_policy_json FROM research_input_snapshots WHERE snapshot_id = ?",
            (external_session["snapshot_id"],),
        ).fetchone()[0])

    assert default_session["allow_external_search"] is False
    assert default_policy["retrieval_mode"] == "workspace_only"
    assert default_policy["allow_external_search"] is False

    assert external_session["allow_external_search"] is True
    assert external_policy["retrieval_mode"] == "external_allowed"
    assert external_policy["allow_external_search"] is True


def test_research_flow_preserves_workspace_named_source_policy_in_snapshot(
    client_and_ws,
):
    client, ws_id = client_and_ws

    settings_response = client.get(f"/api/workspaces/{ws_id}/settings")
    assert settings_response.status_code == 200, settings_response.text
    settings = settings_response.json()["settings"]
    settings["research_defaults"]["source_policy_name"] = "official"
    update_response = client.put(
        f"/api/workspaces/{ws_id}/settings",
        json={"settings": settings},
    )
    assert update_response.status_code == 200, update_response.text

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        response = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={
                "question": "Official-source policy research",
                "source_scope": "workspace_web",
            },
        )
    assert response.status_code == 200, response.text
    session_id = response.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        coverage = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{session_id}/coverage-plan/confirm"
        )
    assert coverage.status_code == 200, coverage.text

    dag = client.post(
        f"/api/workspaces/{ws_id}/research-sessions/{session_id}/dag-plan/confirm"
    )
    assert dag.status_code == 200, dag.text
    detail = client.get(
        f"/api/workspaces/{ws_id}/research-sessions/{session_id}"
    ).json()

    with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
        source_policy = json.loads(
            conn.execute(
                """
                SELECT source_policy_json
                FROM research_input_snapshots
                WHERE snapshot_id = ?
                """,
                (detail["snapshot_id"],),
            ).fetchone()[0]
        )

    assert source_policy["retrieval_mode"] == "external_allowed"
    assert source_policy["policy_name"] == "official"
    assert source_policy["allowed_source_families"] == [
        "official_doc",
        "company_doc",
        "code",
    ]
    assert source_policy["excluded_source_families"] == [
        "low_quality_web",
        "content_farm",
        "unaffiliated_blog",
    ]
    assert source_policy["min_source_constraint_score"] == 0.7


def test_coverage_auto_confirm_waits_for_deadline(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Wait for coverage deadline"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET coverage_plan_review_deadline_at = ?
            WHERE research_session_id = ?
            """,
            (future, sid),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    assert ResearchFlowOrchestrator(db_path).process_expired_coverage_reviews() == 0
    updated = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert updated["status"] == "coverage_plan_review"


def test_coverage_auto_confirm_respects_disabled_flag(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Do not auto confirm"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET coverage_plan_review_deadline_at = ?, auto_confirm_coverage_plan = 0
            WHERE research_session_id = ?
            """,
            (past, sid),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    assert ResearchFlowOrchestrator(db_path).process_expired_coverage_reviews() == 0
    updated = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert updated["status"] == "coverage_plan_review"


def test_expired_reviews_auto_confirm_to_next_stages(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Auto confirm full review path"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET coverage_plan_review_deadline_at = ?
            WHERE research_session_id = ?
            """,
            (past, sid),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )
    from open_deep_research_app.research_flow.domain.enums import ResearchSessionStatus

    orch = ResearchFlowOrchestrator(db_path)
    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        assert orch.process_expired_coverage_reviews() == 1
    updated = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert updated["status"] == "dag_plan_review"

    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET dag_plan_review_deadline_at = ?
            WHERE research_session_id = ?
            """,
            (past, sid),
        )

    def fake_compile(self, session):
        now = datetime.now(UTC).isoformat()
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                """
                INSERT INTO research_runs (
                    research_run_id, workspace_id, snapshot_id, status, outcome,
                    current_attempt_number, created_at, updated_at
                ) VALUES ('run-auto', ?, 'snapshot-auto', 'queued', NULL, 1, ?, ?)
                """,
                (session.workspace_id, now, now),
            )
        session.snapshot_id = "snapshot-auto"
        session.research_run_id = "run-auto"
        session.status = ResearchSessionStatus.RESEARCH_RUNNING.value
        session.current_stage = ResearchSessionStatus.RESEARCH_RUNNING.value
        self._repo.update(session)

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._compile_and_start_run",
        new=fake_compile,
    ):
        assert orch.process_expired_dag_reviews() == 1
    final = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert final["status"] == "research_running"
    assert final["research_run_id"] == "run-auto"

    history = client.get(f"/api/workspaces/{ws_id}/ui/history").json()
    events = {item["metadata"].get("event") for item in history}
    assert "coverage_plan_auto_confirmed" in events
    assert "dag_plan_auto_confirmed" in events


def test_completed_run_triggers_report_version_without_http_self_call(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Test direct report trigger"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm")
    r2 = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")
    assert r2.status_code == 200, r2.text

    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    run_id = session["research_run_id"]
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        attempt_id = conn.execute(
            "SELECT current_attempt_id FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'completed', outcome = 'complete', completed_at = ?, updated_at = ?
            WHERE research_run_id = ?
            """,
            (now, now, run_id),
        )
        conn.execute(
            """
            UPDATE research_attempts
            SET status = 'completed', finished_at = ?
            WHERE attempt_id = ?
            """,
            (now, attempt_id),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    assert ResearchFlowOrchestrator(db_path).process_completed_runs() == 1

    updated = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert updated["status"] == "report_generating"
    report_version_id = updated["report_version_id"]
    assert report_version_id
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT research_run_id, attempt_id, source_role
            FROM report_version_sources
            WHERE report_version_id = ?
            """,
            (report_version_id,),
        ).fetchone()
    assert row == (run_id, attempt_id, "root")


def test_completed_report_stays_in_processing_and_does_not_block_new_session(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Report processing should remain interactive"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.ResearchFlowOrchestrator._generate_dag_tasks_with_llm",
        return_value=[],
    ):
        client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/coverage-plan/confirm")
    client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/dag-plan/confirm")

    session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    run_id = session["research_run_id"]
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        attempt_id = conn.execute(
            "SELECT current_attempt_id FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE research_runs
            SET status = 'completed', outcome = 'complete', completed_at = ?, updated_at = ?
            WHERE research_run_id = ?
            """,
            (now, now, run_id),
        )
        conn.execute(
            """
            UPDATE research_attempts
            SET status = 'completed', finished_at = ?
            WHERE attempt_id = ?
            """,
            (now, attempt_id),
        )

    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        ResearchFlowOrchestrator,
    )

    orch = ResearchFlowOrchestrator(db_path)
    assert orch.process_completed_runs() == 1
    report_session = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    report_version_id = report_session["report_version_id"]

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE report_versions
            SET status = 'completed', completed_at = ?, updated_at = ?
            WHERE report_version_id = ?
            """,
            (now, now, report_version_id),
        )

    assert orch.process_completed_reports() == 1
    processing = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert processing["status"] == "report_processing"
    assert processing["current_stage"] == "report_processing"
    assert processing["completed_at"] is None

    active = client.get(f"/api/workspaces/{ws_id}/research-sessions/active")
    assert active.status_code == 200, active.text
    assert active.json()["active"] is False

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        next_session = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Next research can start after report processing"},
        )
    assert next_session.status_code == 200, next_session.text
    assert next_session.json()["status"] == "coverage_plan_review"


def test_research_flow_worker_tick_runs_all_auto_advance_lanes():
    from open_deep_research_app.research_flow.worker import run_once

    calls: list[str] = []

    class FakeOrchestrator:
        def process_expired_coverage_reviews(self):
            calls.append("coverage")
            return 1

        def process_expired_dag_reviews(self):
            calls.append("dag")
            return 2

        def process_completed_runs(self):
            calls.append("runs")
            return 3

        def process_completed_reports(self):
            calls.append("reports")
            return 4

    counts = run_once(FakeOrchestrator())

    assert calls == ["coverage", "dag", "runs", "reports"]
    assert counts == {
        "coverage_reviews": 1,
        "dag_reviews": 2,
        "completed_runs": 3,
        "completed_reports": 4,
    }


def test_cancel_session(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Test question"},
        )
    sid = r.json()["research_session_id"]

    r2 = client.post(f"/api/workspaces/{ws_id}/research-sessions/{sid}/cancel")
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "cancelled"


def test_list_sessions(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Question 1"},
        )

    r = client.get(f"/api/workspaces/{ws_id}/research-sessions")
    assert r.status_code == 200
    data = r.json()
    assert "items" in data
    assert len(data["items"]) >= 1


def test_get_active_session(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Active question"},
        )
    sid = r.json()["research_session_id"]

    r2 = client.get(f"/api/workspaces/{ws_id}/research-sessions/active")
    assert r2.status_code == 200, r2.text
    data = r2.json()
    assert data.get("research_session_id") == sid


def test_research_session_assistant_uses_current_qa_service(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Assistant scoped question"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    from open_deep_research_app.qa.domain.enums import QARunStatus
    from open_deep_research_app.qa.domain.models import QAResult

    async def fake_answer(self, **kwargs):
        assert kwargs["workspace_context"].workspace_id == ws_id
        assert kwargs["conversation_id"]
        assert kwargs["user_message_id"]
        assert kwargs["mode"] == "workspace_qa"
        return QAResult(
            qa_run_id="qa-assistant-test",
            status=QARunStatus.SUCCEEDED,
            assistant_message={"message_id": "assistant-message-test"},
        )

    with patch(
        "open_deep_research_app.qa.application.qa_service.WorkspaceQAService.answer",
        new=fake_answer,
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/assistant/messages",
            json={"content": "What should I refine?"},
        )
    assert r2.status_code == 200, r2.text
    data = r2.json()
    assert data["status"] == "succeeded"
    assert data["qa_run_id"] == "qa-assistant-test"
    assert data["message_id"] == "assistant-message-test"

    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conv_row = conn.execute(
            """
            SELECT c.conversation_type, m.model_metadata_json
            FROM research_sessions rs
            JOIN conversations c ON c.conversation_id = rs.assistant_conversation_id
            JOIN messages m ON m.conversation_id = c.conversation_id
            WHERE rs.research_session_id = ? AND m.role = 'user'
            """,
            (sid,),
        ).fetchone()
    assert conv_row is not None
    assert conv_row[0] == "research_preparation"
    metadata = json.loads(conv_row[1])
    assert metadata["scope_type"] == "research_session"
    assert metadata["research_session_id"] == sid
    assert metadata["current_stage"] == "coverage_plan_review"

    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["assistant"]["conversation_id"]

    r3 = client.get(
        f"/api/workspaces/{ws_id}/research-sessions/{sid}/assistant/conversation"
    )
    assert r3.status_code == 200, r3.text
    messages = r3.json()["messages"]
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "What should I refine?"
    assert messages[0]["model_metadata"]["scope_type"] == "research_session"
    assert messages[0]["model_metadata"]["research_session_id"] == sid
    assert messages[0]["context_refs"] == []
    assert messages[0]["citations"] == []


def test_research_session_assistant_injects_stage_context(client_and_ws):
    client, ws_id = client_and_ws

    source_response = client.post(
        f"/api/workspaces/{ws_id}/sources/text",
        json={
            "title": "Assistant Context Source",
            "text": (
                "Research assistants should inspect coverage plans, DAG tasks, "
                "run events, report citations, and verifier findings."
            ),
        },
    )
    assert source_response.status_code == 200, source_response.text
    assert source_response.json()["source"]["ingestion_status"] == "ready"

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Assistant should see the current plan"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    from open_deep_research_app.qa.domain.models import QAAnswerDraft

    captured: dict[str, str] = {}

    async def fake_generate(self, *, context, settings):
        del self, settings
        captured["system_prompt"] = context.system_prompt
        captured["user_prompt"] = context.user_prompt
        return QAAnswerDraft(
            answer_markdown="当前 Workspace 资料不足以支持该结论。",
            insufficient_evidence=True,
        )

    with patch(
        "open_deep_research_app.qa.infrastructure.llm_gateway.WorkspaceQALLMGateway.generate",
        new=fake_generate,
    ):
        r2 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions/{sid}/assistant/messages",
            json={"content": "Which coverage item should I refine?"},
        )

    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "succeeded"
    assert "Research Session Context" in captured["user_prompt"]
    assert f"research_session_id: {sid}" in captured["user_prompt"]
    assert "current_stage: coverage_plan_review" in captured["user_prompt"]
    assert "coverage_plan:" in captured["user_prompt"]
    assert "a2a_definition: A2A definition" in captured["user_prompt"]
    assert "active_review: type=coverage_plan" in captured["user_prompt"]
    assert "过程性摘要" in captured["system_prompt"]


def test_get_session_not_found(client_and_ws):
    client, ws_id = client_and_ws

    r = client.get(f"/api/workspaces/{ws_id}/research-sessions/nonexistent-id")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "RESEARCH_SESSION_NOT_FOUND"


def test_empty_question_rejected(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post(
        f"/api/workspaces/{ws_id}/research-sessions",
        json={"question": ""},
    )
    assert r.status_code == 422


def test_create_session_source_policy_guardrails(client_and_ws):
    client, ws_id = client_and_ws

    r = client.post(
        f"/api/workspaces/{ws_id}/research-sessions",
        json={
            "question": "Policy mismatch",
            "source_scope_mode": "all_ready",
            "allow_external_search": True,
        },
    )
    assert r.status_code == 422

    r2 = client.post(
        f"/api/workspaces/{ws_id}/research-sessions",
        json={
            "question": "Explicit without sources",
            "source_scope_mode": "explicit",
            "selected_workspace_source_ids": [],
        },
    )
    assert r2.status_code == 422

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r3 = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={
                "question": "External allowed research",
                "source_scope_mode": "external_allowed",
            },
        )
    assert r3.status_code == 200, r3.text
    session_id = r3.json()["research_session_id"]
    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{session_id}").json()
    assert detail["source_scope_mode"] == "external_allowed"
    assert detail["allow_external_search"] is True
    assert detail["selected_workspace_source_ids"] == []

    r4 = client.post(
        f"/api/workspaces/{ws_id}/research-sessions",
        json={
            "question": "Contradictory external policy",
            "source_scope": "workspace_only",
            "source_scope_mode": "external_allowed",
        },
    )
    assert r4.status_code == 422


def test_create_session_combines_explicit_sources_with_gap_web_policy(client_and_ws):
    client, ws_id = client_and_ws

    source_response = client.post(
        f"/api/workspaces/{ws_id}/sources/text",
        json={
            "title": "Explicit Source",
            "text": "This source should remain selected when web-for-gaps is enabled.",
        },
    )
    assert source_response.status_code == 200, source_response.text
    source_id = source_response.json()["source"]["workspace_source_id"]

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        response = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={
                "question": "Use explicit workspace evidence with gap web search",
                "source_scope": "web_for_gaps",
                "source_scope_mode": "explicit",
                "selected_workspace_source_ids": [source_id],
            },
        )

    assert response.status_code == 200, response.text
    session_id = response.json()["research_session_id"]
    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{session_id}").json()

    assert detail["source_scope"] == "web_for_gaps"
    assert detail["source_scope_mode"] == "explicit"
    assert detail["allow_external_search"] is True
    assert detail["selected_workspace_source_ids"] == [source_id]


def test_create_session_accepts_agentx_product_controls(client_and_ws):
    client, ws_id = client_and_ws
    captured_config = {}

    async def fake_core_coverage_plan(*, research_brief, configurable, config):
        del research_brief, config
        captured_config["research_model"] = configurable.research_model
        return _fake_core_coverage_plan()

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_core_coverage_plan",
        side_effect=fake_core_coverage_plan,
    ):
        response = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={
                "question": "Run verified full with gap web search",
                "depth": "verified_full",
                "review_mode": "auto",
                "source_scope": "web_for_gaps",
                "model_matrix": {
                    "base_model": "deepseek:deepseek-v4-flash",
                    "route_overrides": {
                        "planning": {
                            "mode": "explicit",
                            "model": "deepseek:planning-test",
                        }
                    },
                },
            },
        )

    assert response.status_code == 200, response.text
    session_id = response.json()["research_session_id"]
    detail = client.get(f"/api/workspaces/{ws_id}/research-sessions/{session_id}").json()

    assert detail["depth"] == "verified_full"
    assert detail["review_mode"] == "auto"
    assert detail["source_scope"] == "web_for_gaps"
    assert detail["source_scope_mode"] == "all_ready"
    assert detail["allow_external_search"] is True
    assert detail["auto_confirm_coverage_plan"] is True
    assert detail["auto_confirm_dag_plan"] is True
    assert detail["model_matrix"]["route_overrides"]["planning"]["model"] == (
        "deepseek:planning-test"
    )
    assert captured_config["research_model"] == "deepseek:planning-test"


def test_session_read_model_embeds_run_and_report_detail(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Explain workspace-grounded research"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]

    run_id = f"run-{uuid.uuid4().hex}"
    attempt_id = f"attempt-{uuid.uuid4().hex}"
    report_version_id = f"rv-{uuid.uuid4().hex}"
    conversation_id = f"conv-{uuid.uuid4().hex}"
    user_message_id = f"msg-{uuid.uuid4().hex}"
    followup_context_id = f"fu-{uuid.uuid4().hex}"
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO research_runs (
                research_run_id, workspace_id, snapshot_id, status, outcome,
                current_attempt_id, current_attempt_number, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, ws_id, "snapshot-for-read-model", "completed", "complete", attempt_id, 1, now, now),
        )
        conn.execute(
            """
            INSERT INTO research_attempts (
                attempt_id, research_run_id, attempt_number, status,
                evidence_store_path, created_at, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (attempt_id, run_id, 1, "completed", "/tmp/evidence.db", now, now, now),
        )
        conn.execute(
            """
            INSERT INTO research_run_events (
                event_id, research_run_id, attempt_id, sequence_number,
                event_type, phase, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"event-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                1,
                "run_completed",
                "execution",
                json.dumps({"elapsed_seconds": 1.2}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO research_run_artifacts (
                artifact_id, research_run_id, attempt_id, artifact_type,
                content_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                f"artifact-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                "coverage_trace",
                json.dumps({"items": [{"coverage_item_id": "ci1", "item_key": "cov_0", "title": "Core", "status": "covered", "evidence_count": 2}]}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO research_run_artifacts (
                artifact_id, research_run_id, attempt_id, artifact_type,
                content_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                f"artifact-{uuid.uuid4().hex}",
                run_id,
                attempt_id,
                "dag_plan",
                json.dumps({"tasks": [{"task_id": "T1", "status": "SUCCESS", "coverage_ids": ["cov_0"]}]}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO report_versions (
                report_version_id, workspace_id, root_run_id, version_number,
                status, source_set_checksum, created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (report_version_id, ws_id, run_id, 1, "completed", "checksum", now, now, now),
        )
        conn.execute(
            """
            INSERT INTO report_version_sources (
                report_version_source_id, report_version_id, research_run_id,
                attempt_id, source_role, selection_order, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (f"rvs-{uuid.uuid4().hex}", report_version_id, run_id, attempt_id, "root", 0, now),
        )
        conn.execute(
            """
            INSERT INTO report_version_artifacts (
                artifact_id, report_version_id, artifact_type, content_text, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (f"rva-{uuid.uuid4().hex}", report_version_id, "final_report", "# Final Report\n\nReady.", now),
        )
        conn.execute(
            """
            INSERT INTO report_version_artifacts (
                artifact_id, report_version_id, artifact_type, content_json, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                f"rva-{uuid.uuid4().hex}",
                report_version_id,
                "citation_map",
                json.dumps({"citation_count": 1, "citations": [{"marker": "[1]"}]}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO report_version_artifacts (
                artifact_id, report_version_id, artifact_type, content_json, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                f"rva-{uuid.uuid4().hex}",
                report_version_id,
                "composite_coverage",
                json.dumps({
                    "items": [
                        {
                            "coverage_item_id": "ci1",
                            "item_key": "cov_0",
                            "title": "Core",
                            "status": "weak",
                            "evidence_count": 1,
                        }
                    ],
                    "coverage_summary": {
                        "total": 1,
                        "covered": 0,
                        "weak": 1,
                        "missing": 0,
                        "pending": 0,
                        "coverage_ratio": 0.0,
                    },
                }),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO conversations (
                conversation_id, workspace_id, conversation_type, title, report_id,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                ws_id,
                "report_followup",
                "Report follow-up",
                report_version_id,
                "active",
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO messages (
                message_id, conversation_id, role, content, citations_json,
                context_refs_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_message_id, conversation_id, "user", "Explain citation [1]", "[]", "[]", now, now),
        )
        conn.execute(
            """
            INSERT INTO report_followup_contexts (
                followup_context_id, workspace_id, conversation_id, report_version_id,
                scope_checksum, scope_mode, scope_manifest_json,
                allow_workspace_latest, allow_external_search, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
            """,
            (
                followup_context_id,
                ws_id,
                conversation_id,
                report_version_id,
                "scope-checksum",
                "strict_report",
                "{}",
                "active",
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO qa_runs (
                qa_run_id, workspace_id, conversation_id, user_message_id,
                status, original_query, source_scope_json, retrieval_profile,
                retrieval_scope_mode, report_version_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"qa-{uuid.uuid4().hex}",
                ws_id,
                conversation_id,
                user_message_id,
                "completed",
                "Explain citation [1]",
                "{}",
                "hybrid",
                "strict_report",
                report_version_id,
                now,
                now,
            ),
        )
        conn.execute(
            """
            UPDATE research_sessions
            SET status = ?, current_stage = ?, research_run_id = ?, report_version_id = ?
            WHERE research_session_id = ?
            """,
            ("report_processing", "report_processing", run_id, report_version_id, sid),
        )

    r2 = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}")
    assert r2.status_code == 200, r2.text
    data = r2.json()
    assert data["research_run_detail"]["run"]["research_run_id"] == run_id
    assert data["research_run_detail"]["coverage_items"][0]["title"] == "Core"
    assert data["research_run_detail"]["task_items"][0]["task_id"] == "T1"
    assert data["report_detail"]["final_report"].startswith("# Final Report")
    assert data["report_detail"]["citation_map"]["citation_count"] == 1
    assert data["report_detail"]["coverage_summary"]["weak"] == 1
    followups = data["report_detail"]["followup_contexts"]
    assert followups[0]["followup_context_id"] == followup_context_id
    assert followups[0]["conversation_id"] == conversation_id
    assert followups[0]["scope_mode"] == "strict_report"
    assert followups[0]["qa_run_count"] == 1
    event_types = {event["event_type"] for event in data["events"]}
    assert "research_session_created" in event_types
    assert "run_completed" in event_types
    assert "report_version_created" in event_types
    assert "report_artifact_created" in event_types

    report = client.get(f"/api/workspaces/{ws_id}/ui/report-versions/{report_version_id}")
    assert report.status_code == 200, report.text
    report_data = report.json()
    assert report_data["coverage_summary"]["weak"] == 1
    assert report_data["coverage_items"][0]["coverage_item_id"] == "ci1"
    assert report_data["coverage_items"][0]["status"] == "weak"


def test_session_read_model_exposes_errors_in_process_log(client_and_ws):
    client, ws_id = client_and_ws

    with patch(
        "open_deep_research_app.research_flow.application.research_flow_orchestrator.generate_coverage_draft",
        return_value=_fake_coverage_items(),
    ):
        r = client.post(
            f"/api/workspaces/{ws_id}/research-sessions",
            json={"question": "Question that will fail later"},
        )
    assert r.status_code == 200, r.text
    sid = r.json()["research_session_id"]
    now = _now_iso()
    db_path = os.environ["AGENTX_APP_DB_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE research_sessions
            SET status = ?, current_stage = ?, failed_stage = ?,
                error_code = ?, error_message = ?, retryable = 1, updated_at = ?
            WHERE research_session_id = ?
            """,
            (
                "failed",
                "report_generating",
                "report_generating",
                "REPORT_FAILED",
                "Report worker failed",
                now,
                sid,
            ),
        )

    data = client.get(f"/api/workspaces/{ws_id}/research-sessions/{sid}").json()
    assert data["status"] == "failed"
    assert data["errors"][0]["event_type"] == "session_error"
    assert data["errors"][0]["payload"]["error_code"] == "REPORT_FAILED"
    assert data["errors"][0]["payload"]["retryable"] is True
