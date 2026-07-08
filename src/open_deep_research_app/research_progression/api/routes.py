"""Phase 6 research progression API routes."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Request

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_progression.api.schemas import (
    ChildRunResponse,
    CoverageRerunRequest,
    CoverageRerunResponse,
    LineageResponse,
    ReportVersionListResponse,
    ReportVersionRequest,
    ReportVersionResponse,
    RerunOptionsResponse,
    TaskRerunRequest,
    TaskRerunResponse,
)
from open_deep_research_app.research_progression.application.child_snapshot_compiler import (
    ChildSnapshotCompiler,
)
from open_deep_research_app.research_progression.application.coverage_aggregation_service import (
    CoverageAggregationService,
)
from open_deep_research_app.research_progression.application.lineage_service import (
    LineageService,
)
from open_deep_research_app.research_progression.application.rerun_options_service import (
    RerunOptionsService,
)
from open_deep_research_app.research_progression.application.targeted_rerun_service import (
    TargetedRerunService,
)
from open_deep_research_app.research_progression.domain.enums import (
    ReportVersionStatus,
    SourceRole,
)
from open_deep_research_app.research_progression.domain.errors import (
    REPORT_VERSION_CONFLICT,
    RESEARCH_RUN_NOT_FOUND,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportVersion,
    ReportVersionSource,
    TargetedCoverageRequest,
    TargetedTaskRequest,
)
from open_deep_research_app.research_progression.infrastructure.coverage_trace_reader import (
    CoverageTraceReader,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ReportFollowupContextRepository,
    ReportVersionArtifactRepository,
    ReportVersionRepository,
    ReportVersionSourceRepository,
    ResearchRunRelationRepository,
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["research-progression"])


def _run_repo():
    return ResearchRunRepository()


def _relation_repo():
    return ResearchRunRelationRepository()


def _derivation_repo():
    return SnapshotDerivationRepository()


def _snapshot_repo():
    return SnapshotRepository()


def _rv_repo():
    return ReportVersionRepository()


def _rv_source_repo():
    return ReportVersionSourceRepository()


def _rv_artifact_repo():
    return ReportVersionArtifactRepository()


def _fu_repo():
    return ReportFollowupContextRepository()


def _artifact_repo():
    return ResearchArtifactRepository()


def _attempt_repo():
    return ResearchAttemptRepository()


def _event_repo():
    return ResearchEventRepository()


def _workspace_repo():
    return WorkspaceRepository()


def _coverage_trace_reader():
    return CoverageTraceReader()


def _guard():
    return WorkspaceAccessGuard(_workspace_repo())


def _check_readable(workspace_id: str):
    _guard().require_readable_workspace(workspace_id)


def _check_mutable(workspace_id: str):
    _guard().require_mutable_workspace(workspace_id)


def _require_workspace_run(workspace_id: str, run_id: str):
    run = _run_repo().get(run_id)
    if run is None or run.workspace_id != workspace_id:
        raise AppError(
            code=RESEARCH_RUN_NOT_FOUND,
            message="Research run not found.",
            status_code=404,
        )
    return run


def _lineage_service():
    return LineageService(
        relation_repo=_relation_repo(),
        run_repo=_run_repo(),
    )


def _rerun_options_service():
    return RerunOptionsService(
        run_repo=_run_repo(),
        relation_repo=_relation_repo(),
    )


def _targeted_rerun_service():
    return TargetedRerunService(
        run_repo=_run_repo(),
        relation_repo=_relation_repo(),
        derivation_repo=_derivation_repo(),
        attempt_repo=_attempt_repo(),
        event_repo=_event_repo(),
        snapshot_compiler=_snapshot_compiler(),
    )


def _snapshot_compiler():
    return ChildSnapshotCompiler(
        run_repo=_run_repo(),
        snapshot_repo=_snapshot_repo(),
        derivation_repo=_derivation_repo(),
    )


def _coverage_aggregation():
    return CoverageAggregationService(
        run_repo=_run_repo(),
        attempt_repo=_attempt_repo(),
        artifact_repo=_artifact_repo(),
        rv_repo=_rv_repo(),
        rv_source_repo=_rv_source_repo(),
        coverage_trace_reader=_coverage_trace_reader(),
    )


# --- Run Lineage ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/lineage",
    response_model=LineageResponse,
)
async def get_lineage(workspace_id: str, run_id: str, request: Request):
    _check_readable(workspace_id)
    _require_workspace_run(workspace_id, run_id)
    service = _lineage_service()
    lineage = service.get_lineage(run_id)
    return LineageResponse.from_domain(lineage)


# --- Rerun Options ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/rerun-options",
    response_model=RerunOptionsResponse,
)
async def get_rerun_options(workspace_id: str, run_id: str, request: Request):
    _check_readable(workspace_id)
    _require_workspace_run(workspace_id, run_id)
    service = _rerun_options_service()
    return service.get_rerun_options(run_id)


# --- Coverage Reruns ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/coverage-reruns",
    response_model=CoverageRerunResponse,
    status_code=202,
)
async def create_coverage_rerun(
    workspace_id: str,
    run_id: str,
    body: CoverageRerunRequest,
    request: Request,
):
    _check_mutable(workspace_id)
    _require_workspace_run(workspace_id, run_id)
    service = _targeted_rerun_service()
    result = service.create_coverage_rerun(
        TargetedCoverageRequest(
            research_run_id=run_id,
            target_coverage_ids=body.target_coverage_ids,
            reason=body.reason,
        )
    )
    return result


# --- Task Reruns ---


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/task-reruns",
    response_model=TaskRerunResponse,
    status_code=202,
)
async def create_task_rerun(
    workspace_id: str,
    run_id: str,
    body: TaskRerunRequest,
    request: Request,
):
    _check_mutable(workspace_id)
    _require_workspace_run(workspace_id, run_id)
    service = _targeted_rerun_service()
    result = service.create_task_rerun(
        TargetedTaskRequest(
            research_run_id=run_id,
            source_task_ids=body.source_task_ids,
            reason=body.reason,
        )
    )
    return result


# --- Children ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{run_id}/children",
    response_model=list[ChildRunResponse],
)
async def get_children(workspace_id: str, run_id: str, request: Request):
    _check_readable(workspace_id)
    _require_workspace_run(workspace_id, run_id)
    relations = _relation_repo().get_children(run_id)
    return [ChildRunResponse.from_domain(r) for r in relations]


# --- Report Versions ---


@router.get(
    "/api/workspaces/{workspace_id}/research-runs/{root_run_id}/report-versions",
    response_model=ReportVersionListResponse,
)
async def list_report_versions(
    workspace_id: str, root_run_id: str, request: Request
):
    _check_readable(workspace_id)
    _require_workspace_run(workspace_id, root_run_id)
    versions = _rv_repo().list_by_root_run(root_run_id)
    return ReportVersionListResponse(
        versions=[ReportVersionResponse.from_domain(v) for v in versions]
    )


@router.get(
    "/api/research-runs/{root_run_id}/report-versions",
    response_model=ReportVersionListResponse,
)
async def list_report_versions_plain(root_run_id: str, request: Request):
    versions = _rv_repo().list_by_root_run(root_run_id)
    return ReportVersionListResponse(
        versions=[ReportVersionResponse.from_domain(v) for v in versions]
    )


@router.post(
    "/api/workspaces/{workspace_id}/research-runs/{root_run_id}/report-versions",
    response_model=ReportVersionResponse,
    status_code=201,
)
async def create_report_version(
    workspace_id: str,
    root_run_id: str,
    body: ReportVersionRequest,
    request: Request,
):
    _check_mutable(workspace_id)
    root_run = _require_workspace_run(workspace_id, root_run_id)
    run_repo = _run_repo()

    run_ids = body.result_set_run_ids
    if root_run_id not in run_ids:
        run_ids = [root_run_id] + run_ids

    attempts: dict[str, str] = {}
    roles: dict[str, str] = {}
    for rid in run_ids:
        r = run_repo.get(rid)
        if r is None or r.workspace_id != workspace_id:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message=f"Research run not found: {rid}",
                status_code=404,
            )
        if r.current_attempt_id:
            attempts[rid] = r.current_attempt_id
        roles[rid] = "root" if rid == root_run_id else "coverage_rerun"

    from open_deep_research_app.research_progression.domain.evidence_refs import (
        calculate_source_set_checksum,
    )

    checksum = calculate_source_set_checksum(run_ids, attempts, roles)

    existing = _rv_repo().get_by_checksum(root_run_id, checksum)
    if existing is not None:
        raise AppError(
            code=REPORT_VERSION_CONFLICT,
            message="A report version with this source set already exists.",
            status_code=409,
        )

    latest = _rv_repo().get_latest(root_run_id)
    version_number = (latest.version_number + 1) if latest else 1

    now = datetime.now(UTC)
    rv_id = uuid7_str()

    rv = ReportVersion(
        report_version_id=rv_id,
        workspace_id=root_run.workspace_id,
        root_run_id=root_run_id,
        version_number=version_number,
        parent_report_version_id=body.parent_report_version_id,
        status=ReportVersionStatus.queued,
        source_set_checksum=checksum,
        created_at=now,
        updated_at=now,
    )

    saved_rv = _rv_repo().create(rv)

    source_repo = _rv_source_repo()
    for idx, rid in enumerate(run_ids):
        attempt_id = attempts.get(rid, "")
        role = "root" if rid == root_run_id else "coverage_rerun"
        source = ReportVersionSource(
            report_version_source_id=uuid7_str(),
            report_version_id=rv_id,
            research_run_id=rid,
            attempt_id=attempt_id,
            source_role=SourceRole(role),
            selection_order=idx,
            include_evidence=True,
            include_trace=(rid == root_run_id),
            created_at=now,
        )
        source_repo.create(source)

    return ReportVersionResponse.from_domain(saved_rv)


@router.post(
    "/api/research-runs/{root_run_id}/report-versions",
    response_model=ReportVersionResponse,
    status_code=201,
)
async def create_report_version_plain(
    root_run_id: str,
    body: ReportVersionRequest,
    request: Request,
):
    root_run = _run_repo().get(root_run_id)
    if root_run is None:
        raise AppError(
            code=RESEARCH_RUN_NOT_FOUND,
            message="Root research run not found.",
            status_code=404,
        )
    return await create_report_version(
        root_run.workspace_id,
        root_run_id,
        body,
        request,
    )


# --- Report Version Detail (hosted in report_review/api/routes.py) ---
