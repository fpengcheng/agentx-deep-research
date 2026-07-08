"""Phase 5 research runs API routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from open_deep_research_app.deep_research_contracts.application.contract_rebuild_service import (
    ContractRebuildService,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.api.schemas import (
    ArtifactResponse,
    AttemptResponse,
    CancelResponse,
    CreateRunRequest,
    EventResponse,
    ReportResponse,
    RetryResponse,
    RunListResponse,
    RunResponse,
)
from open_deep_research_app.research_runs.application.run_service import (
    ResearchRunService,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)
from open_deep_research_app.storage.paths import get_workspace_root
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["research-runs"])


def _run_repo():
    return ResearchRunRepository()


def _attempt_repo():
    return ResearchAttemptRepository()


def _event_repo():
    return ResearchEventRepository()


def _artifact_repo():
    return ResearchArtifactRepository()


def _snapshot_repo():
    return SnapshotRepository()


def _workspace_repo():
    return WorkspaceRepository()


def _path_resolver():
    return RunPathResolver(get_workspace_root())


def _guard():
    return WorkspaceAccessGuard(_workspace_repo())


def _run_service():
    return ResearchRunService(
        run_repo=_run_repo(),
        attempt_repo=_attempt_repo(),
        event_repo=_event_repo(),
        artifact_repo=_artifact_repo(),
        snapshot_repo=_snapshot_repo(),
        path_resolver=_path_resolver(),
        access_guard=_guard(),
    )


def _contract_rebuild_service():
    return ContractRebuildService()


def _check_workspace_active(workspace_id: str):
    _guard().require_mutable_workspace(workspace_id)


# --- Create Run ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs",
    response_model=RunResponse,
    status_code=201,
)
async def create_run(
    workspace_id: str,
    body: CreateRunRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.create_run(
        workspace_id=workspace_id,
        snapshot_id=body.snapshot_id,
        conversation_id=body.conversation_id,
        trigger_message_id=body.trigger_message_id,
        idempotency_key=body.idempotency_key,
    )
    return RunResponse.from_domain(run)


# --- Get Run ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}",
    response_model=RunResponse,
)
async def get_run(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")
    return RunResponse.from_domain(run)


# --- List Runs ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs",
    response_model=RunListResponse,
)
async def list_runs(
    workspace_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    runs = service.list_runs(workspace_id)
    return RunListResponse.from_domain(runs)


# --- Get Attempts ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/attempts",
    response_model=list[AttemptResponse],
)
async def get_attempts(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")
    attempts = service.get_attempts(run_id)
    return [AttemptResponse.from_domain(a) for a in attempts]


# --- Get Events ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/events",
    response_model=list[EventResponse],
)
async def get_run_events(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")
    events = service.get_events(run_id)
    return [EventResponse.from_domain(e) for e in events]


# --- Get Artifacts ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/artifacts",
    response_model=list[ArtifactResponse],
)
async def get_artifacts(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")
    artifacts = service.get_artifacts(run_id)
    return [ArtifactResponse.from_domain(a) for a in artifacts]


# --- Get Artifact Detail ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/artifacts/{artifact_id}",
    response_model=ArtifactResponse,
)
async def get_artifact_detail(
    workspace_id: str,
    run_id: str,
    artifact_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    artifact = service.get_artifact(artifact_id)
    if artifact is None or artifact.research_run_id != run_id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return ArtifactResponse.from_domain(artifact)


# --- Get Report ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/report",
    response_model=ReportResponse,
)
async def get_report(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")

    if run.final_report_artifact_id is None:
        raise HTTPException(status_code=404, detail="Report not ready")

    artifact = service.get_artifact(run.final_report_artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Report artifact not found")

    return ReportResponse(
        artifact_id=artifact.artifact_id,
        content_text=artifact.content_text,
        file_path=artifact.file_path,
        generated_at=artifact.created_at,
    )


# --- Rebuild AgentX Contracts ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/contracts/rebuild",
)
async def rebuild_run_contract(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    result = _contract_rebuild_service().rebuild_run_contract(
        workspace_id=workspace_id,
        research_run_id=run_id,
    )
    return result.to_dict()


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild",
)
async def rebuild_run_source_lifecycle(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    result = _contract_rebuild_service().rebuild_run_source_lifecycle(
        workspace_id=workspace_id,
        research_run_id=run_id,
    )
    return result.to_dict()


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/repair-summary/rebuild",
)
async def rebuild_run_repair_summary(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    result = _contract_rebuild_service().rebuild_run_repair_summary(
        workspace_id=workspace_id,
        research_run_id=run_id,
    )
    return result.to_dict()


# --- Retry Run ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/retry",
    response_model=RetryResponse,
)
async def retry_run(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")

    updated = service.retry_run(run_id)
    return RetryResponse(
        research_run_id=updated.research_run_id,
        status=updated.status.value,
        new_attempt_id=updated.current_attempt_id or "",
        new_attempt_number=updated.current_attempt_number,
    )


# --- Cancel Run ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/cancel",
    response_model=CancelResponse,
)
async def cancel_run(
    workspace_id: str,
    run_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _run_service()
    run = service.get_run(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found")

    updated = service.cancel_run(run_id)
    return CancelResponse(
        research_run_id=updated.research_run_id,
        status=updated.status.value,
    )
