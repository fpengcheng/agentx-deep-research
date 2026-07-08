"""Research Flow user-action application service."""

from __future__ import annotations

from pathlib import Path

from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
    ResearchFlowOrchestrator,
)
from open_deep_research_app.research_flow.application.research_flow_read_model_service import (
    ResearchFlowReadModelService,
)
from open_deep_research_app.research_flow.domain.errors import (
    active_session_exists,
    session_not_found,
)
from open_deep_research_app.research_flow.domain.models import (
    CreateSessionRequest,
    ResearchSession,
)
from open_deep_research_app.research_flow.repository import ResearchSessionRepository
from open_deep_research_app.storage.paths import get_app_db_path
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


class ResearchFlowService:
    """Handle user-initiated Research Flow actions.

    The orchestrator remains responsible for automatic progression and side
    effects; this service owns workspace/session lookup and user action routing.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else get_app_db_path()
        self._repo = ResearchSessionRepository(self._db_path)
        self._orchestrator = ResearchFlowOrchestrator(self._db_path)
        self._read_model = ResearchFlowReadModelService(self._db_path)

    def create_session(
        self,
        workspace_id: str,
        body: CreateSessionRequest,
    ) -> ResearchSession:
        existing = self._repo.find_active_by_workspace(workspace_id)
        if existing:
            raise active_session_exists(workspace_id)

        session = ResearchSession(
            research_session_id=uuid7_str(),
            workspace_id=workspace_id,
            question=body.question,
            title=f"Research: {body.question[:80]}",
            source_scope_mode=body.source_scope_mode,
            selected_workspace_source_ids=body.selected_workspace_source_ids,
            allow_external_search=body.allow_external_search,
            depth=body.depth,
            review_mode=body.review_mode,
            source_scope=body.source_scope or "workspace_only",
            model_matrix=body.model_matrix,
            auto_confirm_coverage_plan=body.review_mode == "auto",
            auto_confirm_dag_plan=body.review_mode == "auto",
            coverage_plan_review_seconds=body.coverage_plan_review_seconds,
            dag_plan_review_seconds=body.dag_plan_review_seconds,
        )
        return self._orchestrator.start_session(session)

    def get_active_session(self, workspace_id: str) -> dict:
        return self._read_model.get_active_session(workspace_id) or {"active": False}

    def get_session_read_model(self, workspace_id: str, session_id: str) -> dict:
        data = self._read_model.get_session_read_model(workspace_id, session_id)
        if not data:
            raise session_not_found(session_id)
        return data

    def list_sessions(self, workspace_id: str) -> list[dict]:
        return self._read_model.list_sessions(workspace_id)

    def get_session_entity(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self._repo.get(session_id)
        if not session or session.workspace_id != workspace_id:
            raise session_not_found(session_id)
        return session

    def save_session(self, session: ResearchSession) -> None:
        self._repo.update(session)

    def update_coverage_plan(
        self,
        workspace_id: str,
        session_id: str,
        items: list[dict],
    ) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.update_coverage_plan(session, items)

    def confirm_coverage_plan(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.confirm_coverage_plan(session)

    def update_dag_plan(
        self,
        workspace_id: str,
        session_id: str,
        tasks: list[dict],
    ) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.update_dag_plan(session, tasks)

    def confirm_dag_plan(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.confirm_dag_plan(session)

    def cancel_session(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.cancel_session(session)

    def retry_session(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.retry_session(session)

    def reopen_coverage_plan(self, workspace_id: str, session_id: str) -> ResearchSession:
        session = self.get_session_entity(workspace_id, session_id)
        return self._orchestrator.reopen_coverage_plan(session)
