"""Phase 4 research control API routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from open_deep_research_app.research_control.api.schemas import (
    CompileRequest,
    ConfirmRequest,
    CoveragePlanResponse,
    CoverageUpdateRequest,
    CoverageVersionResponse,
    CreateCoverageRequest,
    CreatePlanRequest,
    GenerateCoverageDraftRequest,
    GenerateCoverageDraftResponse,
    GeneratePlanDraftRequest,
    GeneratePlanDraftResponse,
    PlanResponse,
    PlanVersionResponse,
    SnapshotResponse,
    UpdateDraftRequest,
)
from open_deep_research_app.research_control.application.coverage_service import (
    CoveragePlanService,
)
from open_deep_research_app.research_control.application.plan_service import (
    ResearchPlanService,
)
from open_deep_research_app.research_control.application.research_input_compiler import (
    ResearchInputCompiler,
)
from open_deep_research_app.research_control.domain.enums import GenerationMethod
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
    SnapshotRepository,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["research-control"])


def _plan_repo():
    return ResearchPlanRepository()


def _coverage_repo():
    return CoveragePlanRepository()


def _workspace_repo():
    return WorkspaceRepository()


def _settings_repo():
    return WorkspaceSettingsVersionRepository()


def _source_repo():
    return WorkspaceSourceRepository()


def _snapshot_repo():
    return SnapshotRepository()


def _plan_service():
    return ResearchPlanService(
        plan_repo=_plan_repo(),
        workspace_repo=_workspace_repo(),
        settings_repo=_settings_repo(),
    )


def _coverage_service():
    return CoveragePlanService(
        coverage_repo=_coverage_repo(),
        plan_repo=_plan_repo(),
    )


def _compiler():
    return ResearchInputCompiler(
        plan_repo=_plan_repo(),
        coverage_repo=_coverage_repo(),
        snapshot_repo=_snapshot_repo(),
        settings_repo=_settings_repo(),
        source_repo=_source_repo(),
    )


def _guard():
    return WorkspaceAccessGuard(_workspace_repo())


def _check_workspace_active(workspace_id: str):
    _guard().require_mutable_workspace(workspace_id)


# --- Plan Draft Generation ---


@router.post(
    "/api/workspaces/{workspace_id}/research-plan-drafts/generate",
    response_model=GeneratePlanDraftResponse,
)
async def generate_plan_draft_preview(
    workspace_id: str,
    body: GeneratePlanDraftRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    content, gen_info = service.generate_draft_preview(
        workspace_id=workspace_id,
        research_question=body.research_question,
        config={"configurable": {}},
        conversation_id=body.conversation_id,
        user_constraints=body.user_constraints or "",
    )
    return GeneratePlanDraftResponse(content=content, generation=gen_info)


# --- Research Plans ---


@router.post(
    "/api/workspaces/{workspace_id}/research-plans",
    response_model=PlanVersionResponse,
    status_code=201,
)
async def create_plan(
    workspace_id: str,
    body: CreatePlanRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    method = GenerationMethod(body.generation_method)
    service = _plan_service()
    version = service.create_plan(
        workspace_id=workspace_id,
        content=body.content,
        generation_method=method,
        generation_metadata=body.generation_metadata,
        created_from_message_id=body.created_from_message_id,
    )
    return PlanVersionResponse.from_domain(version)


@router.get(
    "/api/workspaces/{workspace_id}/research-plans",
    response_model=list[PlanResponse],
)
async def list_plans(workspace_id: str, request: Request):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    plans = service.list_plans(workspace_id)
    return [PlanResponse.from_domain(p) for p in plans]


@router.get(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}",
    response_model=PlanResponse,
)
async def get_plan(workspace_id: str, plan_id: str, request: Request):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    plan = service.get_plan(workspace_id, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return PlanResponse.from_domain(plan)


@router.get(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions",
    response_model=list[PlanVersionResponse],
)
async def list_plan_versions(workspace_id: str, plan_id: str, request: Request):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    versions = service.list_versions(plan_id)
    return [PlanVersionResponse.from_domain(v) for v in versions]


@router.post(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions",
    response_model=PlanVersionResponse,
    status_code=201,
)
async def create_plan_version(
    workspace_id: str,
    plan_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    versions = service.list_versions(plan_id)
    if not versions:
        raise HTTPException(status_code=404, detail="Plan has no versions")
    base = versions[0]
    version = service.create_new_version(
        workspace_id=workspace_id,
        research_plan_id=plan_id,
        base_version_id=base.plan_version_id,
    )
    return PlanVersionResponse.from_domain(version)


@router.put(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}",
    response_model=PlanVersionResponse,
)
async def update_plan_draft(
    workspace_id: str,
    plan_id: str,
    version_id: str,
    body: UpdateDraftRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    version = service.replace_draft(
        workspace_id=workspace_id,
        plan_version_id=version_id,
        expected_content_hash=body.expected_content_hash,
        content=body.content,
    )
    return PlanVersionResponse.from_domain(version)


@router.post(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}/confirm",
    response_model=PlanVersionResponse,
)
async def confirm_plan(
    workspace_id: str,
    plan_id: str,
    version_id: str,
    body: ConfirmRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    version = service.confirm_version(
        workspace_id=workspace_id,
        plan_version_id=version_id,
        expected_content_hash=body.expected_content_hash,
    )
    return PlanVersionResponse.from_domain(version)


@router.post(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/archive",
)
async def archive_plan(workspace_id: str, plan_id: str, request: Request):
    _check_workspace_active(workspace_id)
    service = _plan_service()
    service.archive_plan(workspace_id, plan_id)
    return {"status": "archived"}


# --- Coverage Draft Generation ---


@router.post(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-drafts/generate",
    response_model=GenerateCoverageDraftResponse,
)
async def generate_coverage_draft_preview(
    workspace_id: str,
    plan_id: str,
    body: GenerateCoverageDraftRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    items_data, gen_info = service.generate_draft_preview(
        workspace_id=workspace_id,
        plan_version_id=body.plan_version_id,
        config={"configurable": {}},
    )
    return GenerateCoverageDraftResponse(items=items_data, generation=gen_info)


# --- Coverage Plans ---


@router.post(
    "/api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-plans",
    response_model=CoverageVersionResponse,
    status_code=201,
)
async def create_coverage(
    workspace_id: str,
    plan_id: str,
    body: CreateCoverageRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    version = service.create_coverage_plan(
        workspace_id=workspace_id,
        research_plan_id=plan_id,
        plan_version_id=body.plan_version_id,
        items_data=body.items,
    )
    return CoverageVersionResponse.from_domain(version)


@router.get(
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}",
    response_model=CoveragePlanResponse,
)
async def get_coverage_plan(
    workspace_id: str,
    coverage_plan_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    plan = service.get_plan(workspace_id, coverage_plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Coverage plan not found")
    return CoveragePlanResponse.from_domain(plan)


@router.get(
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions",
    response_model=list[CoverageVersionResponse],
)
async def list_coverage_versions(
    workspace_id: str,
    coverage_plan_id: str,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    versions = service.list_versions(coverage_plan_id)
    return [CoverageVersionResponse.from_domain(v) for v in versions]


@router.post(
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions",
    response_model=CoverageVersionResponse,
    status_code=201,
)
async def create_coverage_version(
    workspace_id: str,
    coverage_plan_id: str,
    body: CreateCoverageRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    version = service.create_new_version(
        workspace_id=workspace_id,
        coverage_plan_id=coverage_plan_id,
        plan_version_id=body.plan_version_id,
        items_data=body.items,
    )
    return CoverageVersionResponse.from_domain(version)


@router.put(
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}",
    response_model=CoverageVersionResponse,
)
async def update_coverage_draft(
    workspace_id: str,
    coverage_plan_id: str,
    version_id: str,
    body: CoverageUpdateRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    version = service.replace_draft_items(
        workspace_id=workspace_id,
        coverage_version_id=version_id,
        expected_content_hash=body.expected_content_hash,
        items_data=body.items,
    )
    return CoverageVersionResponse.from_domain(version)


@router.post(
    "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}/confirm",
    response_model=CoverageVersionResponse,
)
async def confirm_coverage(
    workspace_id: str,
    coverage_plan_id: str,
    version_id: str,
    body: ConfirmRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    service = _coverage_service()
    version = service.confirm_version(
        workspace_id=workspace_id,
        coverage_version_id=version_id,
        expected_content_hash=body.expected_content_hash,
    )
    return CoverageVersionResponse.from_domain(version)


# --- Snapshot ---


@router.post(
    "/api/workspaces/{workspace_id}/research-input-snapshots",
    response_model=SnapshotResponse,
    status_code=201,
)
async def compile_snapshot(
    workspace_id: str,
    body: CompileRequest,
    request: Request,
):
    _check_workspace_active(workspace_id)
    compiler = _compiler()
    snapshot = compiler.compile(
        workspace_id=workspace_id,
        plan_version_id=body.plan_version_id,
        coverage_version_id=body.coverage_version_id,
        settings_version_id=body.settings_version_id,
        source_scope_mode=body.source_scope_mode,
        explicit_source_ids=body.explicit_source_ids,
    )
    return SnapshotResponse.from_domain(snapshot)


@router.get(
    "/api/workspaces/{workspace_id}/research-input-snapshots",
    response_model=list[SnapshotResponse],
)
async def list_snapshots(workspace_id: str, request: Request):
    _check_workspace_active(workspace_id)
    repo = _snapshot_repo()
    snapshots = repo.list_by_workspace(workspace_id)
    return [SnapshotResponse.from_domain(s) for s in snapshots]


@router.get(
    "/api/workspaces/{workspace_id}/research-input-snapshots/{snapshot_id}",
    response_model=SnapshotResponse,
)
async def get_snapshot(workspace_id: str, snapshot_id: str, request: Request):
    _check_workspace_active(workspace_id)
    repo = _snapshot_repo()
    snapshot = repo.get(workspace_id, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return SnapshotResponse.from_domain(snapshot)
