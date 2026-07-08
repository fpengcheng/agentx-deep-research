"""Guided Research API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from open_deep_research_app.db.app_db import get_app_db_path
from open_deep_research_app.guided_research.application.orchestrator import (
    GuidedResearchOrchestrator,
)
from open_deep_research_app.guided_research.domain.models import GuidedResearchSession
from open_deep_research_app.guided_research.repository import GuidedResearchSessionRepository
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
)
from open_deep_research_app.workspace.application.access_guard import WorkspaceAccessGuard
from open_deep_research_app.workspace.infrastructure.repositories import WorkspaceRepository

router = APIRouter(tags=["guided-research"])


def _guard(workspace_id: str):
    repo = WorkspaceRepository(get_app_db_path())
    WorkspaceAccessGuard(workspace_repo=repo).require_workspace(workspace_id)


def _orchestrator():
    return GuidedResearchOrchestrator(get_app_db_path())


def _repo():
    return GuidedResearchSessionRepository(get_app_db_path())


def _plan_repo():
    return ResearchPlanRepository(get_app_db_path())


def _coverage_repo():
    return CoveragePlanRepository(get_app_db_path())


class CreateSessionRequest(BaseModel):
    question: str = Field(min_length=1)
    source_scope_mode: str = "all_ready"
    selected_workspace_source_ids: list[str] = Field(default_factory=list)
    allow_external_search: bool = False
    plan_review_seconds: int = 60
    coverage_review_seconds: int = 60


@router.post(
    "/api/workspaces/{workspace_id}/guided-research-sessions",
)
def create_session(
    workspace_id: str,
    body: CreateSessionRequest,
    request: Request,
    orchestrator: Annotated[GuidedResearchOrchestrator, Depends(_orchestrator)],
):
    _guard(workspace_id)
    session = GuidedResearchSession(
        workspace_id=workspace_id,
        question=body.question,
        source_scope_mode=body.source_scope_mode,
        selected_workspace_source_ids=body.selected_workspace_source_ids,
        allow_external_search=body.allow_external_search,
        plan_review_seconds=body.plan_review_seconds,
        coverage_review_seconds=body.coverage_review_seconds,
    )
    result = orchestrator.start_session(session)
    return result.model_dump(mode="json")


@router.get(
    "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}",
)
def get_session(
    workspace_id: str,
    session_id: str,
    request: Request,
    session_repo: Annotated[GuidedResearchSessionRepository, Depends(_repo)],
):
    _guard(workspace_id)
    session = session_repo.get(session_id)
    if session is None or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Session not found")
    result = session.model_dump(mode="json")
    # Enrich with plan/coverage content if available
    plan_data = None
    coverage_data = None
    if session.plan_version_id:
        try:
            plan_repo = _plan_repo()
            version = plan_repo.get_version(workspace_id, session.plan_version_id)
            if version:
                plan_data = {
                    "plan_id": session.plan_id,
                    "version_id": session.plan_version_id,
                    "status": str(version.status),
                    "content": version.content.model_dump(mode="json") if hasattr(version, "content") and version.content else {},
                }
        except Exception:
            pass
    if session.coverage_version_id:
        try:
            cov_repo = _coverage_repo()
            cov_version = cov_repo.get_version(workspace_id, session.coverage_version_id)
            if cov_version:
                items_data = [i.model_dump(mode="json") if hasattr(i, "model_dump") else i
                              for i in cov_version.items] if hasattr(cov_version, "items") else []
                coverage_data = {
                    "coverage_id": session.coverage_id,
                    "version_id": session.coverage_version_id,
                    "status": str(cov_version.status),
                    "items": items_data,
                }
        except Exception:
            pass
    result["plan"] = plan_data
    result["coverage"] = coverage_data
    return result


@router.get(
    "/api/workspaces/{workspace_id}/guided-research-sessions",
)
def list_sessions(
    workspace_id: str,
    request: Request,
    session_repo: Annotated[GuidedResearchSessionRepository, Depends(_repo)],
):
    _guard(workspace_id)
    sessions = session_repo.list_by_workspace(workspace_id)
    return [s.model_dump(mode="json") for s in sessions]


@router.post(
    "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}/confirm",
)
def confirm_session(
    workspace_id: str,
    session_id: str,
    request: Request,
    session_repo: Annotated[GuidedResearchSessionRepository, Depends(_repo)],
    orchestrator: Annotated[GuidedResearchOrchestrator, Depends(_orchestrator)],
):
    _guard(workspace_id)
    session = session_repo.get(session_id)
    if session is None or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Session not found")
    result = orchestrator.confirm_now(session)
    return result.model_dump(mode="json")


@router.post(
    "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}/cancel",
)
def cancel_session(
    workspace_id: str,
    session_id: str,
    request: Request,
    session_repo: Annotated[GuidedResearchSessionRepository, Depends(_repo)],
    orchestrator: Annotated[GuidedResearchOrchestrator, Depends(_orchestrator)],
):
    _guard(workspace_id)
    session = session_repo.get(session_id)
    if session is None or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Session not found")
    result = orchestrator.cancel_session(session)
    return result.model_dump(mode="json")
