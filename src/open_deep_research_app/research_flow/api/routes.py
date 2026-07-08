"""Research Flow API routes."""

import logging

from fastapi import APIRouter

from open_deep_research_app.research_flow.application.research_flow_service import (
    ResearchFlowService,
)
from open_deep_research_app.research_flow.domain.models import (
    AssistantMessageRequest,
    CreateSessionRequest,
    UpdateCoveragePlanRequest,
    UpdateDAGPlanRequest,
)
from open_deep_research_app.storage.paths import get_app_db_path
from open_deep_research_app.workspace.application.access_guard import WorkspaceAccessGuard

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["research-flow"])


def _guard(workspace_id: str) -> dict:
    from open_deep_research_app.workspace.infrastructure.repositories import WorkspaceRepository

    return WorkspaceAccessGuard(WorkspaceRepository(get_app_db_path())).require_workspace(workspace_id)


def _resolve_workspace_id(workspace_id_or_slug: str) -> str:
    """Resolve slug or UUID to canonical workspace_id UUID."""
    ws = _guard(workspace_id_or_slug)
    return ws["workspace_id"]


def _service() -> ResearchFlowService:
    return ResearchFlowService(get_app_db_path())


def _build_assistant_workflow_context(session_view: dict) -> str:
    lines = [
        f"research_session_id: {session_view.get('research_session_id')}",
        f"question: {session_view.get('question')}",
        f"status: {session_view.get('status')}",
        f"current_stage: {session_view.get('current_stage')}",
        (
            "source_policy: "
            f"mode={session_view.get('source_scope_mode')}, "
            f"allow_external_search={session_view.get('allow_external_search')}"
        ),
    ]

    coverage_plan = session_view.get("coverage_plan") or {}
    coverage_items = coverage_plan.get("items") or []
    if coverage_items:
        lines.append("coverage_plan:")
        for item in coverage_items[:8]:
            lines.append(
                "- "
                f"{item.get('item_key') or item.get('coverage_item_id')}: "
                f"{item.get('title')} | priority={item.get('priority')} | "
                f"status={item.get('status') or 'draft'} | "
                f"expected_output={item.get('expected_output') or item.get('description') or ''}"
            )
    elif coverage_plan:
        lines.append(f"coverage_plan_id: {coverage_plan.get('coverage_plan_id')}")

    dag_plan = session_view.get("dag_plan") or {}
    dag_tasks = dag_plan.get("tasks") or []
    if dag_tasks:
        lines.append("dag_plan:")
        for task in dag_tasks[:10]:
            lines.append(
                "- "
                f"{task.get('task_id')}: {task.get('title')} | "
                f"priority={task.get('priority')} | "
                f"depends_on={task.get('depends_on') or []} | "
                f"expected_output={task.get('expected_output') or ''}"
            )

    run = session_view.get("research_run") or {}
    if run:
        lines.append(
            "research_run: "
            f"id={run.get('research_run_id')}, status={run.get('status')}, "
            f"outcome={run.get('outcome')}"
        )

    report = session_view.get("report") or {}
    if report:
        lines.append(
            "report: "
            f"id={report.get('report_version_id')}, status={report.get('status')}, "
            f"version={report.get('version_number')}"
        )

    report_detail = session_view.get("report_detail") or {}
    citation_map = report_detail.get("citation_map") or {}
    if citation_map:
        lines.append(
            "report_citations: "
            f"citation_count={citation_map.get('citation_count')}, "
            f"parent_citation_count={citation_map.get('parent_citation_count')}"
        )

    verification = session_view.get("verification") or {}
    if verification:
        lines.append(
            "verification: "
            f"id={verification.get('verification_run_id')}, "
            f"status={verification.get('status')}"
        )

    review = session_view.get("review") or {}
    if review:
        lines.append(
            "active_review: "
            f"type={review.get('type')}, deadline_at={review.get('deadline_at')}, "
            f"remaining_seconds={review.get('remaining_seconds')}"
        )

    errors = session_view.get("errors") or []
    if errors:
        lines.append("errors:")
        for error in errors[:3]:
            lines.append(f"- {error.get('stage')}: {error.get('message')}")

    return "\n".join(lines)


@router.post("/workspaces/{workspace_id}/research-sessions")
def create_session(workspace_id: str, body: CreateSessionRequest):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().create_session(ws_id, body)

    return {
        "research_session_id": result.research_session_id,
        "status": result.status,
        "current_stage": result.current_stage,
    }


@router.get("/workspaces/{workspace_id}/research-sessions/active")
def get_active_session(workspace_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    return _service().get_active_session(ws_id)


@router.get("/workspaces/{workspace_id}/research-sessions/{session_id}")
def get_session(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    return _service().get_session_read_model(ws_id, session_id)


@router.get("/workspaces/{workspace_id}/research-sessions")
def list_sessions(workspace_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    return {"items": _service().list_sessions(ws_id)}


@router.patch("/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan")
def update_coverage_plan(workspace_id: str, session_id: str, body: UpdateCoveragePlanRequest):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().update_coverage_plan(ws_id, session_id, body.items)
    return {"status": result.status}


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan/confirm")
def confirm_coverage_plan(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().confirm_coverage_plan(ws_id, session_id)
    return {"status": result.status, "current_stage": result.current_stage}


@router.patch("/workspaces/{workspace_id}/research-sessions/{session_id}/dag-plan")
def update_dag_plan(workspace_id: str, session_id: str, body: UpdateDAGPlanRequest):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().update_dag_plan(ws_id, session_id, body.tasks)
    return {"status": result.status}


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/dag-plan/confirm")
def confirm_dag_plan(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().confirm_dag_plan(ws_id, session_id)
    return {"status": result.status, "current_stage": result.current_stage}


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/cancel")
def cancel_session(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().cancel_session(ws_id, session_id)
    return {"status": result.status}


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/retry")
def retry_session(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().retry_session(ws_id, session_id)
    return {"status": result.status, "current_stage": result.current_stage}


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/coverage-plan/reopen")
def reopen_coverage_plan(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    result = _service().reopen_coverage_plan(ws_id, session_id)
    return {
        "status": result.status,
        "current_stage": result.current_stage,
        "coverage_version_id": result.coverage_version_id,
    }


@router.post("/workspaces/{workspace_id}/research-sessions/{session_id}/assistant/messages")
def send_assistant_message(workspace_id: str, session_id: str, body: AssistantMessageRequest):
    ws_id = _resolve_workspace_id(workspace_id)
    flow_service = _service()
    session = flow_service.get_session_entity(ws_id, session_id)
    session_view = flow_service.get_session_read_model(ws_id, session_id)

    from open_deep_research_app.qa.api.routes import (
        _qa_service,
        _workspace_context,
    )
    from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
        _run_coroutine_sync,
    )
    from open_deep_research_app.workspace.domain.settings import WorkspaceQaPolicy
    from open_deep_research_app.workspace.infrastructure.repositories import (
        WorkspaceSettingsVersionRepository,
    )

    workspace_context = _workspace_context(ws_id)
    qa_service = _qa_service()
    conv_service = qa_service.conversation_service

    if not session.assistant_conversation_id:
        conv = conv_service.create_conversation(
            workspace_id=ws_id,
            title=f"Research Assistant: {session.question[:40]}",
            conversation_type="research_preparation",
        )
        session.assistant_conversation_id = conv["conversation_id"]
        flow_service.save_session(session)

    conv_id = session.assistant_conversation_id
    msg = conv_service.create_message(
        workspace_id=ws_id,
        conversation_id=conv_id,
        role="user",
        content=body.content,
        citations=[],
        context_refs=[],
        model_metadata={
            "scope_type": "research_session",
            "research_session_id": session.research_session_id,
            "current_stage": session.current_stage,
        },
    )

    try:
        settings_row = WorkspaceSettingsVersionRepository(get_app_db_path()).get_active_for_workspace(ws_id)
        qa_settings = WorkspaceQaPolicy.model_validate(
            (settings_row or {}).get("settings", {}).get("qa_policy", {})
        )
        result = _run_coroutine_sync(qa_service.answer(
            workspace_context=workspace_context,
            conversation_id=conv_id,
            user_message_id=msg["message_id"],
            mode="workspace_qa",
            qa_settings=qa_settings,
            workflow_context=_build_assistant_workflow_context(session_view),
        ))
        return {
            "message_id": result.assistant_message["message_id"] if result.assistant_message else None,
            "qa_run_id": result.qa_run_id,
            "status": result.status.value if hasattr(result.status, "value") else str(result.status),
        }
    except Exception as exc:
        logger.warning("Assistant answer failed: %s", exc)
        return {"message_id": msg["message_id"], "status": "failed", "error": str(exc)[:200]}


@router.get("/workspaces/{workspace_id}/research-sessions/{session_id}/assistant/conversation")
def get_assistant_conversation(workspace_id: str, session_id: str):
    ws_id = _resolve_workspace_id(workspace_id)
    session = _service().get_session_entity(ws_id, session_id)

    if not session.assistant_conversation_id:
        return {"messages": []}

    from open_deep_research_app.workspace.infrastructure.repositories import MessageRepository

    msg_repo = MessageRepository(get_app_db_path())
    messages = msg_repo.list_for_conversation(session.assistant_conversation_id)
    return {
        "conversation_id": session.assistant_conversation_id,
        "messages": [
            {
                "message_id": m["message_id"],
                "role": m["role"],
                "content": m["content"],
                "created_at": m["created_at"],
                "citations": m.get("citations", []),
                "context_refs": m.get("context_refs", []),
                "model_metadata": m.get("model_metadata") or {},
            }
            for m in messages
        ],
    }
