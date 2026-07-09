"""Phase 7 BFF Read Model API routes — frontend-friendly GET endpoints.

Prefix: /api/workspaces/{workspace_id}/ui
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_app_db_path
from open_deep_research_app.ui_read_models.application.chunk_inspector_service import (
    ChunkInspectorService,
)
from open_deep_research_app.ui_read_models.application.dashboard_service import DashboardService
from open_deep_research_app.ui_read_models.application.evidence_resolver_service import (
    EvidenceResolverService,
)
from open_deep_research_app.ui_read_models.application.history_service import HistoryService
from open_deep_research_app.ui_read_models.application.qa_view_service import QAViewService
from open_deep_research_app.ui_read_models.application.report_view_service import ReportViewService
from open_deep_research_app.ui_read_models.application.research_control_view_service import (
    ResearchControlViewService,
)
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)
from open_deep_research_app.ui_read_models.application.source_view_service import SourceViewService
from open_deep_research_app.ui_read_models.application.verification_view_service import (
    VerificationViewService,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ChunkDetailView,
    ConversationDetailView,
    EvidenceGraphView,
    EvidenceResolveBatchView,
    EvidenceResolveTarget,
    HistoryTimelineItem,
    PdfPageGeometryView,
    ReportVersionFullView,
    ReportVersionListView,
    ResearchControlView,
    ResearchRunArtifactsView,
    ResearchRunAuditView,
    ResearchRunCitationEvidenceView,
    ResearchRunClaimEvidenceView,
    ResearchRunCoverageView,
    ResearchRunDetailView,
    ResearchRunDiscoveryView,
    ResearchRunEventsView,
    ResearchRunEvidenceMapSummaryView,
    ResearchRunEvidenceMapView,
    ResearchRunListView,
    ResearchRunOverviewView,
    ResearchRunSourceLifecycleView,
    ResearchRunSourcesView,
    ResearchRunTaskView,
    RunChunkListView,
    SourceChunkListView,
    SourceDetailView,
    SourceLibraryView,
    VerificationDetailView,
    VerificationListView,
    WorkspaceDashboardView,
)
from open_deep_research_app.workspace.application.access_guard import WorkspaceAccessGuard
from open_deep_research_app.workspace.infrastructure.repositories import WorkspaceRepository

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ui-read-models"])

PREFIX = "/api/workspaces/{workspace_id}/ui"


def _guard(workspace_id: str):
    repo = WorkspaceRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(workspace_repo=repo)
    access_guard.require_workspace(workspace_id)


def _audit_file_response(
    artifact_key: str,
    audit: dict,
) -> FileResponse:
    artifact = audit.get(artifact_key)
    if artifact is None or artifact.status != "present" or not artifact.raw_path:
        raise HTTPException(status_code=404, detail="Audit artifact not found.")
    return FileResponse(
        artifact.raw_path,
        media_type="application/json",
        filename=artifact.name,
    )


def _dashboard_service():
    return DashboardService(get_app_db_path())


def _run_service():
    return ResearchRunViewService(get_app_db_path())


def _report_service():
    return ReportViewService(get_app_db_path())


def _resolver_service():
    return EvidenceResolverService(get_app_db_path())


def _source_service():
    return SourceViewService(get_app_db_path())


def _chunk_service():
    return ChunkInspectorService(get_app_db_path())


def _qa_service():
    return QAViewService(get_app_db_path())


def _rc_service():
    return ResearchControlViewService(get_app_db_path())


def _verification_service():
    return VerificationViewService(get_app_db_path())


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/dashboard",
    response_model=WorkspaceDashboardView,
)
def get_dashboard(
    workspace_id: str,
    request: Request,
    service: Annotated[DashboardService, Depends(_dashboard_service)],
) -> WorkspaceDashboardView:
    _guard(workspace_id)
    try:
        return service.build_dashboard(workspace_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# Research Runs
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs",
    response_model=ResearchRunListView,
)
def list_research_runs_ui(
    workspace_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunListView:
    _guard(workspace_id)
    return service.list_runs(workspace_id)


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}",
    response_model=ResearchRunDetailView,
)
def get_research_run_detail(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunDetailView:
    _guard(workspace_id)
    try:
        return service.build_detail(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/overview",
    response_model=ResearchRunOverviewView,
)
def get_research_run_overview(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunOverviewView:
    _guard(workspace_id)
    try:
        return service.build_overview(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/coverage",
    response_model=ResearchRunCoverageView,
)
def get_research_run_coverage(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunCoverageView:
    _guard(workspace_id)
    try:
        return service.build_coverage_view(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/tasks",
    response_model=ResearchRunTaskView,
)
def get_research_run_tasks(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunTaskView:
    _guard(workspace_id)
    try:
        return service.build_task_view(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/sources",
    response_model=ResearchRunSourcesView,
)
def get_research_run_sources(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunSourcesView:
    _guard(workspace_id)
    try:
        return service.build_sources_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/discovery",
    response_model=ResearchRunDiscoveryView,
)
def get_research_run_discovery(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunDiscoveryView:
    _guard(workspace_id)
    try:
        return service.build_discovery_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/source-lifecycle",
    response_model=ResearchRunSourceLifecycleView,
)
def get_research_run_source_lifecycle(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunSourceLifecycleView:
    _guard(workspace_id)
    try:
        return service.build_source_lifecycle_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/evidence-map/summary",
    response_model=ResearchRunEvidenceMapSummaryView,
)
def get_research_run_evidence_map_summary(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunEvidenceMapSummaryView:
    _guard(workspace_id)
    try:
        return service.build_evidence_map_summary(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/evidence-map/claims",
    response_model=ResearchRunClaimEvidenceView,
)
def get_research_run_evidence_map_claims(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunClaimEvidenceView:
    _guard(workspace_id)
    try:
        return service.build_claim_evidence_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/evidence-map/citations",
    response_model=ResearchRunCitationEvidenceView,
)
def get_research_run_evidence_map_citations(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunCitationEvidenceView:
    _guard(workspace_id)
    try:
        return service.build_citation_evidence_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/evidence-map/graph",
)
def get_research_run_evidence_map_graph(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    mode: str = Query("summary", pattern="^(summary|full)$"),
):
    _guard(workspace_id)
    try:
        if mode == "full":
            return service.build_evidence_map_view(
                workspace_id,
                run_id,
                include_graph=True,
            )
        return service.build_evidence_map_summary(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/evidence-map",
    response_model=ResearchRunEvidenceMapView,
)
def get_research_run_evidence_map(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    include_graph: bool = Query(True),
) -> ResearchRunEvidenceMapView:
    _guard(workspace_id)
    try:
        return service.build_evidence_map_view(
            workspace_id,
            run_id,
            include_graph=include_graph,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/audit",
    response_model=ResearchRunAuditView,
)
def get_research_run_audit(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunAuditView:
    _guard(workspace_id)
    try:
        return service.build_audit_view(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/events",
    response_model=ResearchRunEventsView,
)
def get_research_run_events(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ResearchRunEventsView:
    _guard(workspace_id)
    try:
        return service.build_events_view(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/artifacts",
    response_model=ResearchRunArtifactsView,
)
def get_research_run_artifacts(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> ResearchRunArtifactsView:
    _guard(workspace_id)
    try:
        return service.build_artifacts_view(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/audit-artifacts/{artifact_key}",
)
def get_research_run_audit_artifact(
    workspace_id: str,
    run_id: str,
    artifact_key: str,
    request: Request,
    service: Annotated[ResearchRunViewService, Depends(_run_service)],
) -> FileResponse:
    _guard(workspace_id)
    try:
        detail = service.build_audit_view(workspace_id, run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _audit_file_response(artifact_key, detail.audit)


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks",
    response_model=RunChunkListView,
)
def get_research_run_chunks(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> RunChunkListView:
    _guard(workspace_id)
    try:
        return service.list_run_chunks(
            workspace_id,
            run_id,
            limit=limit,
            offset=offset,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/{chunk_id}",
    response_model=ChunkDetailView,
)
def get_research_run_chunk_detail(
    workspace_id: str,
    run_id: str,
    chunk_id: str,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> ChunkDetailView:
    _guard(workspace_id)
    try:
        return service.get_run_chunk_detail(workspace_id, run_id, chunk_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/{document_id}/pages/{page_num}",
    response_model=PdfPageGeometryView,
)
def get_research_run_document_page_geometry(
    workspace_id: str,
    run_id: str,
    document_id: str,
    page_num: int,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> PdfPageGeometryView:
    _guard(workspace_id)
    try:
        return service.get_run_document_page_geometry(
            workspace_id,
            run_id,
            document_id,
            page_num,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/{document_id}/pages/{page_num}/image",
)
def get_research_run_document_page_image(
    workspace_id: str,
    run_id: str,
    document_id: str,
    page_num: int,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> FileResponse:
    _guard(workspace_id)
    try:
        path = service.get_run_document_page_image(
            workspace_id,
            run_id,
            document_id,
            page_num,
        )
        return FileResponse(path, media_type="image/png")
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
    response_model=EvidenceGraphView,
)
def get_research_run_chunk_graph(
    workspace_id: str,
    run_id: str,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
    focus: str = Query("chunk", max_length=64),
    id: str = Query(..., min_length=1, max_length=512),
) -> EvidenceGraphView:
    _guard(workspace_id)
    try:
        return service.build_run_chunk_graph(
            workspace_id,
            run_id,
            focus=focus,
            focus_id=id,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# Report Versions
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/report-versions",
    response_model=ReportVersionListView,
)
def list_report_versions_ui(
    workspace_id: str,
    request: Request,
    service: Annotated[ReportViewService, Depends(_report_service)],
) -> ReportVersionListView:
    _guard(workspace_id)
    return service.list_reports(workspace_id)


@router.get(
    "/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}",
    response_model=ReportVersionFullView,
)
def get_report_version_detail(
    workspace_id: str,
    report_version_id: str,
    request: Request,
    service: Annotated[ReportViewService, Depends(_report_service)],
) -> ReportVersionFullView:
    _guard(workspace_id)
    try:
        return service.build_full_view(workspace_id, report_version_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}/audit-artifacts/{artifact_key}",
)
def get_report_version_audit_artifact(
    workspace_id: str,
    report_version_id: str,
    artifact_key: str,
    request: Request,
    service: Annotated[ReportViewService, Depends(_report_service)],
) -> FileResponse:
    _guard(workspace_id)
    try:
        detail = service.build_full_view(workspace_id, report_version_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _audit_file_response(artifact_key, detail.audit)


# ---------------------------------------------------------------------------
# Source Library
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/sources",
    response_model=SourceLibraryView,
)
def get_source_library(
    workspace_id: str,
    request: Request,
    service: Annotated[SourceViewService, Depends(_source_service)],
) -> SourceLibraryView:
    _guard(workspace_id)
    try:
        return service.build_source_library(workspace_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}",
    response_model=SourceDetailView,
)
def get_source_detail(
    workspace_id: str,
    workspace_source_id: str,
    request: Request,
    service: Annotated[SourceViewService, Depends(_source_service)],
) -> SourceDetailView:
    _guard(workspace_id)
    try:
        return service.build_source_detail(workspace_id, workspace_source_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks",
    response_model=SourceChunkListView,
)
def get_source_chunks(
    workspace_id: str,
    workspace_source_id: str,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> SourceChunkListView:
    _guard(workspace_id)
    try:
        return service.list_source_chunks(workspace_id, workspace_source_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}",
    response_model=ChunkDetailView,
)
def get_source_chunk_detail(
    workspace_id: str,
    workspace_source_id: str,
    chunk_id: str,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> ChunkDetailView:
    _guard(workspace_id)
    try:
        return service.get_source_chunk_detail(
            workspace_id,
            workspace_source_id,
            chunk_id,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/documents/{document_id}/pages/{page_num}",
    response_model=PdfPageGeometryView,
)
def get_source_document_page_geometry(
    workspace_id: str,
    workspace_source_id: str,
    document_id: str,
    page_num: int,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> PdfPageGeometryView:
    _guard(workspace_id)
    try:
        return service.get_source_document_page_geometry(
            workspace_id,
            workspace_source_id,
            document_id,
            page_num,
        )
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/documents/{document_id}/pages/{page_num}/image",
)
def get_source_document_page_image(
    workspace_id: str,
    workspace_source_id: str,
    document_id: str,
    page_num: int,
    request: Request,
    service: Annotated[ChunkInspectorService, Depends(_chunk_service)],
) -> FileResponse:
    _guard(workspace_id)
    try:
        path = service.get_source_document_page_image(
            workspace_id,
            workspace_source_id,
            document_id,
            page_num,
        )
        return FileResponse(path, media_type="image/png")
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# QA Conversation
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/conversations/{conversation_id}",
    response_model=ConversationDetailView,
)
def get_conversation_detail(
    workspace_id: str,
    conversation_id: str,
    request: Request,
    service: Annotated[QAViewService, Depends(_qa_service)],
) -> ConversationDetailView:
    _guard(workspace_id)
    try:
        return service.build_conversation_detail(workspace_id, conversation_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# Research Control
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/research-control",
    response_model=ResearchControlView,
)
def get_research_control(
    workspace_id: str,
    request: Request,
    service: Annotated[ResearchControlViewService, Depends(_rc_service)],
) -> ResearchControlView:
    _guard(workspace_id)
    try:
        return service.build_view(workspace_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/verifications",
    response_model=VerificationListView,
)
def list_verifications_ui(
    workspace_id: str,
    request: Request,
    service: Annotated[VerificationViewService, Depends(_verification_service)],
) -> VerificationListView:
    _guard(workspace_id)
    try:
        return service.build_list(workspace_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/verifications/{verification_run_id}",
    response_model=VerificationDetailView,
)
def get_verification_detail_ui(
    workspace_id: str,
    verification_run_id: str,
    request: Request,
    service: Annotated[VerificationViewService, Depends(_verification_service)],
) -> VerificationDetailView:
    _guard(workspace_id)
    try:
        return service.build_detail(workspace_id, verification_run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/api/workspaces/{workspace_id}/ui/verifications/{verification_run_id}/audit-artifacts/{artifact_key}",
)
def get_verification_audit_artifact(
    workspace_id: str,
    verification_run_id: str,
    artifact_key: str,
    request: Request,
    service: Annotated[VerificationViewService, Depends(_verification_service)],
) -> FileResponse:
    _guard(workspace_id)
    try:
        detail = service.build_detail(workspace_id, verification_run_id)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _audit_file_response(artifact_key, detail.audit)


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

@router.get(
    "/api/workspaces/{workspace_id}/ui/history",
    response_model=list[HistoryTimelineItem],
)
def get_history_ui(
    workspace_id: str,
    request: Request,
    limit: int = 50,
) -> list[HistoryTimelineItem]:
    _guard(workspace_id)
    try:
        service = HistoryService(get_app_db_path())
        return service.build_history(workspace_id, limit)
    except AppError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


# ---------------------------------------------------------------------------
# Evidence Resolver
# ---------------------------------------------------------------------------

class EvidenceResolveRequest(BaseModel):
    targets: list[EvidenceResolveTarget]


@router.post(
    "/api/workspaces/{workspace_id}/ui/evidence/resolve",
    response_model=EvidenceResolveBatchView,
)
def resolve_evidence(
    workspace_id: str,
    body: EvidenceResolveRequest,
    request: Request,
    service: Annotated[EvidenceResolverService, Depends(_resolver_service)],
) -> EvidenceResolveBatchView:
    _guard(workspace_id)
    return service.resolve_batch(workspace_id, body.targets)
