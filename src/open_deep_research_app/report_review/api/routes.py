"""Report review API routes."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Query, Request

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.deep_research_contracts.application.contract_rebuild_service import (
    ContractRebuildService,
)
from open_deep_research_app.report_review.api.schemas import (
    CoverageCompositeResponse,
    EvidenceCompositeResponse,
    FindingResponse,
    FindingsListResponse,
    FollowupContextRequest,
    FollowupContextResponse,
    ReportContentResponse,
    ReportVersionListResponse,
    ReportVersionResponse,
    VerificationRequest,
    VerificationRunResponse,
)
from open_deep_research_app.report_review.application.evidence_index_service import (
    EvidenceIndexService,
)
from open_deep_research_app.report_review.application.followup_context_service import (
    FollowupContextService,
)
from open_deep_research_app.report_review.application.report_generation_service import (
    ReportGenerationService,
)
from open_deep_research_app.report_review.application.report_version_service import (
    ReportVersionService,
)
from open_deep_research_app.report_review.application.verifier_lite_service import (
    VerifierLiteService,
)
from open_deep_research_app.report_review.domain.errors import (
    FOLLOWUP_CONTEXT_CONFLICT,
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.report_review.domain.transitions import (
    is_terminal_rv,
)
from open_deep_research_app.report_review.infrastructure.composite_report_writer_adapter import (
    CompositeReportWriterAdapter,
)
from open_deep_research_app.report_review.infrastructure.report_path_resolver import (
    ReportPathResolver,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportFollowupContextRepository,
    ReportVersionArtifactRepository,
    ReportVersionRepository,
    ReportVersionSourceRepository,
    VerificationFindingRepository,
    VerificationRunRepository,
)
from open_deep_research_app.report_review.infrastructure.verifier_gateway import (
    VerifierGateway,
)
from open_deep_research_app.research_progression.infrastructure.coverage_trace_reader import (
    CoverageTraceReader,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchRunRepository,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["report-review"])


def _workspace_repo():
    from open_deep_research_app.workspace.infrastructure.repositories import (
        WorkspaceRepository,
    )

    return WorkspaceRepository()


def _guard():
    return WorkspaceAccessGuard(_workspace_repo())


def _check_readable(workspace_id: str):
    _guard().require_readable_workspace(workspace_id)


def _check_mutable(workspace_id: str):
    _guard().require_mutable_workspace(workspace_id)


def _rv_repo():
    return ReportVersionRepository()


def _rv_source_repo():
    return ReportVersionSourceRepository()


def _rv_artifact_repo():
    return ReportVersionArtifactRepository()


def _fu_repo():
    return ReportFollowupContextRepository()


def _vr_repo():
    return VerificationRunRepository()


def _finding_repo():
    return VerificationFindingRepository()


def _run_repo():
    return ResearchRunRepository()


def _attempt_repo():
    return ResearchAttemptRepository()


def _artifact_repo():
    return ResearchArtifactRepository()


def _writer_adapter():
    return CompositeReportWriterAdapter()


def _verifier_gateway():
    return VerifierGateway()


def _path_resolver():
    return ReportPathResolver()


def _rv_service():
    return ReportVersionService(
        rv_repo=_rv_repo(),
        rv_source_repo=_rv_source_repo(),
    )


def _generation_service():
    return ReportGenerationService(
        rv_repo=_rv_repo(),
        writer_adapter=_writer_adapter(),
    )


def _evidence_index_service():
    return EvidenceIndexService(
        rv_repo=_rv_repo(),
        rv_source_repo=_rv_source_repo(),
        run_repo=_run_repo(),
        attempt_repo=_attempt_repo(),
    )


def _followup_service():
    return FollowupContextService(
        fu_repo=_fu_repo(),
        rv_repo=_rv_repo(),
    )


def _verifier_lite_service():
    return VerifierLiteService(
        vr_repo=_vr_repo(),
        finding_repo=_finding_repo(),
        rv_repo=_rv_repo(),
        verifier_gateway=_verifier_gateway(),
    )


def _contract_rebuild_service():
    return ContractRebuildService()


# --- Workspace-scoped Report Versions ---


@router.get(
    "/api/workspaces/{workspace_id}/report-versions",
    response_model=ReportVersionListResponse,
)
async def list_workspace_report_versions(
    workspace_id: str,
    root_run_id: str | None = Query(None),
    request: Request = None,
):
    _check_readable(workspace_id)
    service = _rv_service()
    if root_run_id:
        versions = service.list_by_root_run(root_run_id)
    else:
        versions = service.list_by_workspace(workspace_id)
    return ReportVersionListResponse(
        versions=[ReportVersionResponse.from_domain(v) for v in versions]
    )


@router.get(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}",
    response_model=ReportVersionResponse,
)
async def get_workspace_report_version(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_readable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found in this workspace.",
            status_code=404,
        )
    return ReportVersionResponse.from_domain(rv)


# --- Report Version Materialize ---


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/materialize",
    response_model=ReportVersionResponse,
    status_code=202,
)
async def materialize_report_version(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_mutable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found in this workspace.",
            status_code=404,
        )
    updated = await _generation_service().generate_report(report_version_id)
    return ReportVersionResponse.from_domain(updated)


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/baseline/rebuild",
)
async def rebuild_report_baseline(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_mutable(workspace_id)
    result = _contract_rebuild_service().rebuild_report_baseline(
        workspace_id=workspace_id,
        report_version_id=report_version_id,
    )
    return result.to_dict()


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/claim-graph/rebuild",
)
async def rebuild_report_claim_graph(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_mutable(workspace_id)
    result = _contract_rebuild_service().rebuild_report_claim_graph(
        workspace_id=workspace_id,
        report_version_id=report_version_id,
    )
    return result.to_dict()


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/citation-graph/rebuild",
)
async def rebuild_report_citation_graph(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_mutable(workspace_id)
    result = _contract_rebuild_service().rebuild_report_citation_graph(
        workspace_id=workspace_id,
        report_version_id=report_version_id,
    )
    return result.to_dict()


# --- Report Version Detail ---


@router.get(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/report",
    response_model=ReportContentResponse,
)
async def get_report_content(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_readable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found.",
            status_code=404,
        )

    if not is_terminal_rv(rv.status):
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=None,
            report_checksum=rv.report_checksum,
        )

    service = _generation_service()
    content = service.read_report(report_version_id)

    if content is not None:
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=content,
            report_checksum=rv.report_checksum,
        )

    if rv.final_report_artifact_id:
        artifact = _artifact_repo().get(rv.final_report_artifact_id)
        if artifact:
            return ReportContentResponse(
                report_version_id=report_version_id,
                content_text=artifact.content_text,
                file_path=artifact.file_path,
                report_checksum=rv.report_checksum,
            )

    alt_artifacts = _rv_artifact_repo().list_by_report_version(report_version_id)
    report_artifacts = [a for a in alt_artifacts if a.artifact_type == "final_report"]
    if report_artifacts:
        best = report_artifacts[0]
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=best.content_text,
            file_path=best.file_path,
            report_checksum=rv.report_checksum,
        )

    return ReportContentResponse(
        report_version_id=report_version_id,
        content_text=None,
        report_checksum=rv.report_checksum,
    )


@router.get(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/coverage",
    response_model=CoverageCompositeResponse,
)
async def get_coverage_composite(
    workspace_id: str,
    report_version_id: str,
    request: Request,
):
    _check_readable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found.",
            status_code=404,
        )

    # Read persisted composite coverage artifact (not re-compute)
    cov_artifact_id = rv.composite_coverage_artifact_id
    if cov_artifact_id is None:
        raise AppError(
            code="REPORT_COVERAGE_NOT_READY",
            message="Report coverage composite has not been materialized yet.",
            status_code=409,
        )
    from open_deep_research_app.db.app_db import get_connection
    conn = get_connection()
    row = conn.execute(
        "SELECT content_json FROM report_version_artifacts WHERE artifact_id = ? AND report_version_id = ?",
        (cov_artifact_id, report_version_id),
    ).fetchone()
    if row is None or not row["content_json"]:
        raise AppError(
            code="REPORT_COVERAGE_NOT_READY",
            message="Report coverage composite artifact is missing.",
            status_code=409,
        )
    import json
    data = json.loads(row["content_json"])
    return CoverageCompositeResponse(
        root_run_id=data.get("root_run_id", rv.root_run_id),
        report_version_id=report_version_id,
        items=data.get("items", []),
        dependency_graph=data.get("dependency_graph", {}),
        coverage_summary=data.get("coverage_summary", {}),
    )


@router.get(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/evidence",
    response_model=EvidenceCompositeResponse,
)
async def get_evidence_composite(
    workspace_id: str,
    report_version_id: str,
    evidence_ref: str | None = Query(None),
    request: Request = None,
):
    _check_readable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found.",
            status_code=404,
        )

    # Read persisted evidence index artifact (not re-compute)
    ev_artifact_id = rv.evidence_index_artifact_id
    if ev_artifact_id is None:
        raise AppError(
            code="REPORT_EVIDENCE_NOT_READY",
            message="Report evidence index has not been materialized yet.",
            status_code=409,
        )
    from open_deep_research_app.db.app_db import get_connection
    conn = get_connection()
    row = conn.execute(
        "SELECT content_json FROM report_version_artifacts WHERE artifact_id = ? AND report_version_id = ?",
        (ev_artifact_id, report_version_id),
    ).fetchone()
    if row is None or not row["content_json"]:
        raise AppError(
            code="REPORT_EVIDENCE_NOT_READY",
            message="Report evidence index artifact is missing.",
            status_code=409,
        )
    import json
    data = json.loads(row["content_json"])
    entries = data.get("entries", [])
    if evidence_ref:
        entries = [e for e in entries if e.get("global_ref") == evidence_ref]

    return EvidenceCompositeResponse(
        root_run_id=data.get("root_run_id", rv.root_run_id),
        report_version_id=report_version_id,
        total_entries=len(entries),
        entries=entries,
    )


# --- Follow-up Contexts ---


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/follow-up-conversations",
    response_model=FollowupContextResponse,
    status_code=201,
)
async def create_followup_context(
    workspace_id: str,
    report_version_id: str,
    body: FollowupContextRequest,
    request: Request,
):
    _check_mutable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found.",
            status_code=404,
        )

    from open_deep_research_app.research_progression.domain.evidence_refs import (
        calculate_source_set_checksum,
    )

    scope_checksum = calculate_source_set_checksum(
        [rv.root_run_id], {}, {"root": "root"}
    )

    scope_manifest_json = json.dumps(
        {
            "report_version_id": report_version_id,
            "root_run_id": rv.root_run_id,
            "scope_mode": body.scope_mode,
        },
        sort_keys=True,
    ) if body.scope_mode == "strict_report" else None

    ctx = _followup_service().create_followup_context(
        report_version_id=report_version_id,
        conversation_id=body.conversation_id,
        scope_checksum=scope_checksum,
        scope_mode=body.scope_mode,
        scope_manifest_json=scope_manifest_json,
        allow_workspace_latest=body.allow_workspace_latest,
        allow_external_search=body.allow_external_search,
    )

    return FollowupContextResponse.from_domain(ctx)


# --- Verifications ---


@router.post(
    "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications",
    response_model=VerificationRunResponse,
    status_code=202,
)
async def create_verification(
    workspace_id: str,
    report_version_id: str,
    body: VerificationRequest,
    request: Request,
):
    _check_mutable(workspace_id)
    rv = _rv_service().get_report_version(report_version_id)
    if rv.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Report version not found.",
            status_code=404,
        )

    service = _verifier_lite_service()
    vr = service.create_verification_run(
        workspace_id=workspace_id,
        report_version_id=report_version_id,
        verifier_mode=body.verifier_mode,
        verifier_version=body.verifier_version,
    )

    service.seed_initial_finding(vr.verification_run_id)

    return VerificationRunResponse.from_domain(vr)


@router.get(
    "/api/workspaces/{workspace_id}/verifications/{verification_run_id}",
    response_model=VerificationRunResponse,
)
async def get_verification(
    workspace_id: str,
    verification_run_id: str,
    request: Request,
):
    _check_readable(workspace_id)
    vr = _verifier_lite_service().get_verification_run(verification_run_id)
    if vr.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Verification run not found in this workspace.",
            status_code=404,
        )
    return VerificationRunResponse.from_domain(vr)


@router.post(
    "/api/workspaces/{workspace_id}/verifications/{verification_run_id}/retry",
    response_model=VerificationRunResponse,
    status_code=202,
)
async def retry_verification(
    workspace_id: str,
    verification_run_id: str,
    request: Request,
):
    _check_mutable(workspace_id)
    vr = _verifier_lite_service().retry_failed_verification(
        verification_run_id,
        workspace_id=workspace_id,
    )
    return VerificationRunResponse.from_domain(vr)


@router.get(
    "/api/workspaces/{workspace_id}/verifications/{verification_run_id}/findings",
    response_model=FindingsListResponse,
)
async def get_verification_findings(
    workspace_id: str,
    verification_run_id: str,
    request: Request,
):
    _check_readable(workspace_id)
    vr = _verifier_lite_service().get_verification_run(verification_run_id)
    if vr.workspace_id != workspace_id:
        raise AppError(
            code=REPORT_VERSION_NOT_FOUND,
            message="Verification run not found in this workspace.",
            status_code=404,
        )

    findings = _verifier_lite_service().get_findings(verification_run_id)
    return FindingsListResponse(
        findings=[FindingResponse.from_domain(f) for f in findings],
        total_count=len(findings),
    )


# --- Plain (non-workspace-prefixed) duplicates for compatibility ---


@router.get(
    "/api/report-versions/{report_version_id}",
    response_model=ReportVersionResponse,
)
async def get_report_version_plain(report_version_id: str, request: Request):
    rv = _rv_service().get_report_version(report_version_id)
    return ReportVersionResponse.from_domain(rv)


@router.get(
    "/api/report-versions/{report_version_id}/report",
    response_model=ReportContentResponse,
)
async def get_report_content_plain(report_version_id: str, request: Request):
    rv = _rv_service().get_report_version(report_version_id)

    if not is_terminal_rv(rv.status):
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=None,
            report_checksum=rv.report_checksum,
        )

    content = _generation_service().read_report(report_version_id)

    if content is not None:
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=content,
            report_checksum=rv.report_checksum,
        )

    if rv.final_report_artifact_id:
        best = _artifact_repo().get(rv.final_report_artifact_id)
        if best:
            return ReportContentResponse(
                report_version_id=report_version_id,
                content_text=best.content_text,
                file_path=best.file_path,
                report_checksum=rv.report_checksum,
            )

    alt_artifacts = _rv_artifact_repo().list_by_report_version(report_version_id)
    report_artifacts = [a for a in alt_artifacts if a.artifact_type == "final_report"]
    if report_artifacts:
        best = report_artifacts[0]
        return ReportContentResponse(
            report_version_id=report_version_id,
            content_text=best.content_text,
            file_path=best.file_path,
            report_checksum=rv.report_checksum,
        )

    return ReportContentResponse(
        report_version_id=report_version_id,
        content_text=None,
        report_checksum=rv.report_checksum,
    )


@router.get(
    "/api/report-versions/{report_version_id}/coverage",
    response_model=CoverageCompositeResponse,
)
async def get_coverage_composite_plain(report_version_id: str, request: Request):
    from open_deep_research_app.research_progression.application.coverage_aggregation_service import (
        CoverageAggregationService as ProgressionCoverageService,
    )

    service = ProgressionCoverageService(
        run_repo=_run_repo(),
        attempt_repo=_attempt_repo(),
        artifact_repo=_artifact_repo(),
        rv_repo=_rv_repo(),
        rv_source_repo=_rv_source_repo(),
        coverage_trace_reader=CoverageTraceReader(),
    )
    composite = service.build_composite_coverage(report_version_id)

    return CoverageCompositeResponse(
        root_run_id=composite.root_run_id,
        report_version_id=composite.report_version_id,
        items=[item.model_dump(mode="json") for item in composite.items],
        dependency_graph=composite.dependency_graph,
        coverage_summary=composite.coverage_summary,
    )


@router.get(
    "/api/report-versions/{report_version_id}/evidence",
    response_model=EvidenceCompositeResponse,
)
async def get_evidence_composite_plain(
    report_version_id: str,
    evidence_ref: str | None = Query(None),
    request: Request = None,
):
    service = _evidence_index_service()
    index = service.build_evidence_index(report_version_id)

    if evidence_ref:
        entry = service.lookup_evidence_ref(report_version_id, evidence_ref)
        return EvidenceCompositeResponse(
            root_run_id=index.root_run_id,
            report_version_id=index.report_version_id,
            total_entries=1 if entry else 0,
            entries=[entry] if entry else [],
        )

    return EvidenceCompositeResponse(
        root_run_id=index.root_run_id,
        report_version_id=index.report_version_id,
        total_entries=len(index.entries),
        entries=[entry.model_dump(mode="json") for entry in index.entries],
    )


@router.post(
    "/api/report-versions/{report_version_id}/follow-up-conversations",
    response_model=FollowupContextResponse,
    status_code=201,
)
async def create_followup_context_plain(
    report_version_id: str,
    body: FollowupContextRequest,
    request: Request,
):
    rv = _rv_service().get_report_version(report_version_id)

    existing = _fu_repo().get_by_conversation(body.conversation_id)
    if existing is not None:
        raise AppError(
            code=FOLLOWUP_CONTEXT_CONFLICT,
            message="A follow-up context already exists for this conversation.",
            status_code=409,
        )

    from open_deep_research_app.research_progression.domain.evidence_refs import (
        calculate_source_set_checksum,
    )

    scope_checksum = calculate_source_set_checksum(
        [rv.root_run_id], {}, {"root": "root"}
    )

    scope_manifest_json = json.dumps(
        {
            "report_version_id": report_version_id,
            "root_run_id": rv.root_run_id,
            "scope_mode": body.scope_mode,
        },
        sort_keys=True,
    ) if body.scope_mode == "strict_report" else None

    ctx = _followup_service().create_followup_context(
        report_version_id=report_version_id,
        conversation_id=body.conversation_id,
        scope_checksum=scope_checksum,
        scope_mode=body.scope_mode,
        scope_manifest_json=scope_manifest_json,
        allow_workspace_latest=body.allow_workspace_latest,
        allow_external_search=body.allow_external_search,
    )

    return FollowupContextResponse.from_domain(ctx)


@router.post(
    "/api/report-versions/{report_version_id}/verifications",
    response_model=VerificationRunResponse,
    status_code=202,
)
async def create_verification_plain(
    report_version_id: str,
    body: VerificationRequest,
    request: Request,
):
    rv = _rv_service().get_report_version(report_version_id)

    service = _verifier_lite_service()
    vr = service.create_verification_run(
        workspace_id=rv.workspace_id,
        report_version_id=report_version_id,
        verifier_mode=body.verifier_mode,
        verifier_version=body.verifier_version,
    )

    service.seed_initial_finding(vr.verification_run_id)

    return VerificationRunResponse.from_domain(vr)


@router.get(
    "/api/verifications/{verification_run_id}",
    response_model=VerificationRunResponse,
)
async def get_verification_plain(verification_run_id: str, request: Request):
    vr = _verifier_lite_service().get_verification_run(verification_run_id)
    return VerificationRunResponse.from_domain(vr)


@router.post(
    "/api/verifications/{verification_run_id}/retry",
    response_model=VerificationRunResponse,
    status_code=202,
)
async def retry_verification_plain(verification_run_id: str, request: Request):
    vr = _verifier_lite_service().retry_failed_verification(verification_run_id)
    return VerificationRunResponse.from_domain(vr)


@router.get(
    "/api/verifications/{verification_run_id}/findings",
    response_model=FindingsListResponse,
)
async def get_verification_findings_plain(verification_run_id: str, request: Request):
    findings = _verifier_lite_service().get_findings(verification_run_id)
    return FindingsListResponse(
        findings=[FindingResponse.from_domain(f) for f in findings],
        total_count=len(findings),
    )
