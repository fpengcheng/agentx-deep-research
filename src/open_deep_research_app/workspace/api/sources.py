from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from open_deep_research_app.db.app_db import get_app_db_path
from open_deep_research_app.deep_research_contracts.domain.models import (
    SourceLifecycleEvent,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    SourceLifecycleEventRepository,
)
from open_deep_research_app.schemas.common import ErrorResponse
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.lifecycle_service import utc_now_iso
from open_deep_research_app.workspace.application.source_service import (
    WorkspaceSourceService,
)
from open_deep_research_app.workspace.domain.schemas import (
    IngestionEventListResponse,
    IngestionEventResponse,
    IngestionJobListResponse,
    IngestionJobResponse,
    RunSourceBatchPromotionRequest,
    RunSourceBatchPromotionResponse,
    RunSourcePromotionRequest,
    RunSourcePromotionResponse,
    SourceCreateResponse,
    TextSourceCreateRequest,
    UrlSourceCreateRequest,
    WorkspaceSourceListResponse,
    WorkspaceSourceResponse,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    IngestionEventRepository,
    IngestionJobRepository,
    SourceAssetRepository,
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourcePromotionRepository,
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

router = APIRouter(tags=["sources"])


def _normalize_url(value: str | None) -> str:
    return (value or "").strip().rstrip("/")


def _is_official_or_academic_source(source) -> bool:
    family = str(source.source_family or "").lower()
    if family in {
        "official_doc",
        "company_doc",
        "peer_reviewed_journal",
        "academic_preprint",
    }:
        return True
    domain = str(source.domain or "").lower()
    return domain.endswith(".gov") or domain.endswith(".edu") or "arxiv.org" in domain


def _selected_sources_for_promotion(detail, request: RunSourceBatchPromotionRequest):
    mode = request.mode.strip().lower()
    sources = list(detail.source_items)
    if mode == "selected":
        requested_ids = set(request.run_source_ids)
        return [source for source in sources if source.run_source_id in requested_ids]
    if mode in {"cited", "all_cited"}:
        return [source for source in sources if source.citation_count > 0]
    if mode in {"official_academic", "official_or_academic"}:
        return [
            source
            for source in sources
            if source.citation_count > 0 and _is_official_or_academic_source(source)
        ]
    if mode == "citation_safe":
        return [
            source
            for source in sources
            if source.citation_count > 0
            and source.citation_safe
        ]
    if mode == "verified":
        return [
            source
            for source in sources
            if source.citation_count > 0
            and source.verified
        ]
    raise HTTPException(
        status_code=400,
        detail=(
            "Unsupported promotion mode. Use selected, cited, "
            "official_academic, citation_safe, or verified."
        ),
    )


def _promote_run_source_item(
    *,
    workspace_id: str,
    run_id: str,
    source,
    reason: str | None,
    promotion_mode: str,
    service: WorkspaceSourceService,
) -> RunSourcePromotionResponse:
    if not source.url:
        raise HTTPException(
            status_code=400,
            detail="Run source has no URL and cannot be promoted as a URL source.",
        )

    target_url = _normalize_url(source.canonical_url or source.url)
    promotion_metadata = _promotion_metadata_for_source(
        run_id=run_id,
        source=source,
        reason=reason,
    )
    for existing in service.list_sources(workspace_id):
        locator = existing.get("source_locator") or {}
        existing_url = _normalize_url(
            locator.get("url") or locator.get("canonical_url")
        )
        if existing_url and existing_url == target_url:
            updated_locator = {
                **locator,
                "canonical_url": source.canonical_url or locator.get("canonical_url"),
                "promotion_metadata": promotion_metadata,
            }
            updated_source = service.source_repo.update_fields(
                str(existing["workspace_source_id"]),
                fields={
                    "source_locator": updated_locator,
                    "updated_at": utc_now_iso(),
                },
            )
            response = RunSourcePromotionResponse(
                run_source_id=source.run_source_id,
                status="already_promoted",
                source=WorkspaceSourceResponse.model_validate(updated_source),
                job=None,
                promotion_metadata=promotion_metadata,
            )
            _record_source_promotion(
                workspace_id=workspace_id,
                run_id=run_id,
                source=source,
                workspace_source_id=str(existing["workspace_source_id"]),
                promotion_mode=promotion_mode,
                promotion_status=response.status,
                reason=reason,
                promotion_metadata=promotion_metadata,
            )
            return response

    result = service.create_url_source(
        workspace_id,
        url=source.url,
        title=source.title or source.url,
        promotion_metadata=promotion_metadata,
    )
    response = RunSourcePromotionResponse(
        run_source_id=source.run_source_id,
        status="promoted",
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
        promotion_metadata=promotion_metadata,
    )
    _record_source_promotion(
        workspace_id=workspace_id,
        run_id=run_id,
        source=source,
        workspace_source_id=str(result["source"]["workspace_source_id"]),
        promotion_mode=promotion_mode,
        promotion_status=response.status,
        reason=reason,
        promotion_metadata=promotion_metadata,
    )
    return response


def _promotion_metadata_for_source(*, run_id: str, source, reason: str | None) -> dict:
    promotion_metadata = {
        "promoted_from_run_id": run_id,
        "promoted_from_run_source_id": source.run_source_id,
        "promoted_from_document_id": source.document_id,
        "source_origin": source.source_origin,
        "source_family": source.source_family,
        "coverage_ids": source.coverage_ids,
        "task_ids": source.task_ids,
        "citation_count": source.citation_count,
        "evidence_count": source.evidence_count,
        "citation_safe": source.citation_safe,
        "verified": source.verified,
        "verified_claim_ids": source.verified_claim_ids,
        "verified_chunk_ids": source.verified_chunk_ids,
        "trust_score": source.trust_score,
        "reason": reason,
    }
    return promotion_metadata


def _record_source_promotion(
    *,
    workspace_id: str,
    run_id: str,
    source,
    workspace_source_id: str,
    promotion_mode: str,
    promotion_status: str,
    reason: str | None,
    promotion_metadata: dict,
) -> None:
    timestamp = utc_now_iso()
    WorkspaceSourcePromotionRepository(get_app_db_path()).upsert(
        workspace_source_promotion_id=uuid7_str(),
        workspace_id=workspace_id,
        workspace_source_id=workspace_source_id,
        research_run_id=run_id,
        run_source_id=source.run_source_id,
        promoted_from_document_id=source.document_id,
        source_url=source.url,
        canonical_url=source.canonical_url,
        source_origin=source.source_origin,
        source_family=source.source_family,
        promotion_mode=promotion_mode,
        promotion_status=promotion_status,
        reason=reason,
        citation_count=source.citation_count,
        evidence_count=source.evidence_count,
        task_ids=source.task_ids,
        coverage_ids=source.coverage_ids,
        metadata=promotion_metadata,
        created_at=timestamp,
        updated_at=timestamp,
    )
    _record_source_promotion_lifecycle_event(
        workspace_id=workspace_id,
        run_id=run_id,
        source=source,
        workspace_source_id=workspace_source_id,
        promotion_mode=promotion_mode,
        promotion_status=promotion_status,
        reason=reason,
    )


def _record_source_promotion_lifecycle_event(
    *,
    workspace_id: str,
    run_id: str,
    source,
    workspace_source_id: str,
    promotion_mode: str,
    promotion_status: str,
    reason: str | None,
) -> None:
    SourceLifecycleEventRepository(get_app_db_path()).append(
        SourceLifecycleEvent(
            event_id=uuid7_str(),
            workspace_id=workspace_id,
            research_run_id=run_id,
            attempt_id=None,
            candidate_source_id=None,
            run_source_id=source.run_source_id,
            event_stage="workspace_promotion",
            event_type="promoted_to_workspace",
            event_status=promotion_status,
            source_origin=source.source_origin,
            source_family=source.source_family,
            provider=source.provider,
            query=None,
            url=source.url,
            canonical_url=source.canonical_url,
            domain=source.domain,
            title=source.title,
            document_id=source.document_id,
            chunk_id=(
                source.verified_chunk_ids[0]
                if source.verified_chunk_ids
                else None
            ),
            claim_id=(
                source.verified_claim_ids[0]
                if source.verified_claim_ids
                else None
            ),
            citation_key=None,
            task_id=source.task_ids[0] if source.task_ids else None,
            coverage_ids=source.coverage_ids,
            reason_code=promotion_status,
            message=reason,
            payload={
                "sync_source": "live_execution",
                "workspace_source_id": workspace_source_id,
                "promotion_mode": promotion_mode,
                "promotion_status": promotion_status,
                "citation_count": source.citation_count,
                "evidence_count": source.evidence_count,
                "citation_safe": source.citation_safe,
                "verified": source.verified,
            },
            created_at=datetime.now(UTC),
        )
    )


def _source_service() -> WorkspaceSourceService:
    storage = LocalStorageAdapter(get_data_dir())
    path_resolver = WorkspacePathResolver()
    source_repo = WorkspaceSourceRepository(get_app_db_path())
    asset_repo = SourceAssetRepository(get_app_db_path())
    job_repo = IngestionJobRepository(get_app_db_path())
    event_repo = IngestionEventRepository(get_app_db_path())
    settings_repo = WorkspaceSettingsVersionRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(
        workspace_repo=WorkspaceRepository(get_app_db_path())
    )
    evidence_factory = WorkspaceEvidenceStoreFactory(
        storage=storage,
        path_resolver=path_resolver,
    )
    return WorkspaceSourceService(
        access_guard=access_guard,
        settings_repo=settings_repo,
        source_repo=source_repo,
        asset_repo=asset_repo,
        job_repo=job_repo,
        event_repo=event_repo,
        storage=storage,
        path_resolver=path_resolver,
        evidence_factory=evidence_factory,
    )


@router.post(
    "/workspaces/{workspace_id}/sources/url",
    response_model=SourceCreateResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def create_url_source(
    workspace_id: str,
    request: UrlSourceCreateRequest,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> SourceCreateResponse:
    result = service.create_url_source(
        workspace_id,
        url=request.url,
        title=request.title,
        promotion_metadata=request.promotion_metadata,
    )
    return SourceCreateResponse(
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )


@router.post(
    "/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions",
    response_model=RunSourcePromotionResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def promote_run_source(
    workspace_id: str,
    run_id: str,
    request: RunSourcePromotionRequest,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> RunSourcePromotionResponse:
    detail = ResearchRunViewService(get_app_db_path()).build_detail(workspace_id, run_id)
    source = next(
        (
            item
            for item in detail.source_items
            if item.run_source_id == request.run_source_id
        ),
        None,
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Run source was not found.")
    return _promote_run_source_item(
        workspace_id=workspace_id,
        run_id=run_id,
        source=source,
        reason=request.reason,
        promotion_mode="selected",
        service=service,
    )


@router.post(
    "/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions/batch",
    response_model=RunSourceBatchPromotionResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def promote_run_sources_batch(
    workspace_id: str,
    run_id: str,
    request: RunSourceBatchPromotionRequest,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> RunSourceBatchPromotionResponse:
    detail = ResearchRunViewService(get_app_db_path()).build_detail(workspace_id, run_id)
    selected_sources = _selected_sources_for_promotion(detail, request)
    if request.mode.strip().lower() == "selected" and not request.run_source_ids:
        raise HTTPException(
            status_code=400,
            detail="selected promotion mode requires run_source_ids.",
        )

    selected_ids = {source.run_source_id for source in selected_sources}
    skipped = []
    if request.mode.strip().lower() == "selected":
        for run_source_id in request.run_source_ids:
            if run_source_id not in selected_ids:
                skipped.append(
                    {
                        "run_source_id": run_source_id,
                        "reason": "not_found_or_not_promotable",
                    }
                )

    results = []
    for source in selected_sources:
        if not source.url:
            skipped.append(
                {
                    "run_source_id": source.run_source_id,
                    "reason": "missing_url",
                }
            )
            continue
        try:
            results.append(
                _promote_run_source_item(
                    workspace_id=workspace_id,
                    run_id=run_id,
                    source=source,
                    reason=request.reason
                    or f"Batch promotion mode: {request.mode.strip().lower()}",
                    promotion_mode=request.mode.strip().lower(),
                    service=service,
                )
            )
        except HTTPException as exc:
            skipped.append(
                {
                    "run_source_id": source.run_source_id,
                    "reason": str(exc.detail),
                }
            )

    return RunSourceBatchPromotionResponse(
        mode=request.mode.strip().lower(),
        requested_count=len(request.run_source_ids)
        if request.mode.strip().lower() == "selected"
        else len(selected_sources),
        promoted_count=sum(1 for result in results if result.status == "promoted"),
        already_promoted_count=sum(
            1 for result in results if result.status == "already_promoted"
        ),
        skipped_count=len(skipped),
        results=results,
        skipped=skipped,
    )


@router.post(
    "/workspaces/{workspace_id}/sources/text",
    response_model=SourceCreateResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def create_text_source(
    workspace_id: str,
    request: TextSourceCreateRequest,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> SourceCreateResponse:
    result = service.create_text_source(
        workspace_id,
        title=request.title,
        text=request.text,
    )
    return SourceCreateResponse(
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )


@router.post(
    "/workspaces/{workspace_id}/sources/file",
    response_model=SourceCreateResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def create_file_source(
    workspace_id: str,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)] = None,
) -> SourceCreateResponse:
    raw_bytes = file.file.read()
    result = service.create_file_source(
        workspace_id,
        filename=file.filename or "upload",
        raw_bytes=raw_bytes,
        content_type=file.content_type,
        title=title,
    )
    return SourceCreateResponse(
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )


@router.post(
    "/workspaces/{workspace_id}/sources/pdf",
    response_model=SourceCreateResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def create_pdf_source(
    workspace_id: str,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)] = None,
) -> SourceCreateResponse:
    raw_bytes = file.file.read()
    result = service.create_pdf_source(
        workspace_id,
        filename=file.filename or "upload.pdf",
        raw_bytes=raw_bytes,
        content_type=file.content_type,
        title=title,
    )
    return SourceCreateResponse(
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )


@router.get(
    "/workspaces/{workspace_id}/sources",
    response_model=WorkspaceSourceListResponse,
)
def list_sources(
    workspace_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> WorkspaceSourceListResponse:
    items = [
        WorkspaceSourceResponse.model_validate(item)
        for item in service.list_sources(workspace_id)
    ]
    return WorkspaceSourceListResponse(items=items)


@router.get(
    "/workspaces/{workspace_id}/sources/{workspace_source_id}",
    response_model=WorkspaceSourceResponse,
)
def get_source(
    workspace_id: str,
    workspace_source_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> WorkspaceSourceResponse:
    source = service.get_source(workspace_id, workspace_source_id)
    return WorkspaceSourceResponse.model_validate(source)


@router.delete(
    "/workspaces/{workspace_id}/sources/{workspace_source_id}",
    response_model=WorkspaceSourceResponse,
)
def delete_source(
    workspace_id: str,
    workspace_source_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> WorkspaceSourceResponse:
    source = service.delete_source(workspace_id, workspace_source_id)
    return WorkspaceSourceResponse.model_validate(source)


@router.post(
    "/workspaces/{workspace_id}/sources/{workspace_source_id}/reingest",
    response_model=SourceCreateResponse,
)
def reingest_source(
    workspace_id: str,
    workspace_source_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> SourceCreateResponse:
    result = service.reingest_source(workspace_id, workspace_source_id)
    return SourceCreateResponse(
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )


@router.get(
    "/workspaces/{workspace_id}/ingestion-jobs",
    response_model=IngestionJobListResponse,
)
def list_ingestion_jobs(
    workspace_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> IngestionJobListResponse:
    return IngestionJobListResponse(
        items=[
            IngestionJobResponse.model_validate(item)
            for item in service.list_jobs(workspace_id)
        ]
    )


@router.get(
    "/workspaces/{workspace_id}/ingestion-jobs/{job_id}",
    response_model=IngestionJobResponse,
)
def get_ingestion_job(
    workspace_id: str,
    job_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> IngestionJobResponse:
    return IngestionJobResponse.model_validate(service.get_job(workspace_id, job_id))


@router.get(
    "/workspaces/{workspace_id}/ingestion-jobs/{job_id}/events",
    response_model=IngestionEventListResponse,
)
def list_ingestion_events(
    workspace_id: str,
    job_id: str,
    service: Annotated[WorkspaceSourceService, Depends(_source_service)],
) -> IngestionEventListResponse:
    return IngestionEventListResponse(
        items=[
            IngestionEventResponse.model_validate(item)
            for item in service.list_job_events(workspace_id, job_id)
        ]
    )
