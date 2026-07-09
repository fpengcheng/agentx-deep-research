"""Workspace source and ingestion application services."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from open_deep_research.ingestion import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    DocumentIngestionPipeline,
    VlmMediaEnhancer,
)
from open_deep_research.retrieval.providers.base import SearchResultCandidate
from open_deep_research.vlm import build_vision_model_provider
from open_deep_research_app.core.error_sanitizer import (
    sanitize_exception_message,
)
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.application.lifecycle_service import utc_now_iso
from open_deep_research_app.workspace.domain.enums import (
    IngestionEventType,
    IngestionJobStatus,
    IngestionStage,
    SourceType,
    WorkspaceSourceBusinessStatus,
    WorkspaceSourceIngestionStatus,
)
from open_deep_research_app.workspace.domain.errors import (
    CROSS_WORKSPACE_RESOURCE_ACCESS,
    INGESTION_ALREADY_RUNNING,
    INGESTION_FAILED,
    INGESTION_JOB_NOT_FOUND,
    SOURCE_ALREADY_DELETED,
    SOURCE_ASSET_WRITE_FAILED,
    SOURCE_NOT_FOUND,
    WORKSPACE_STORAGE_INCONSISTENT,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.domain.transitions import (
    ensure_workspace_source_business_transition,
    ensure_workspace_source_ingestion_transition,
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
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

logger = logging.getLogger(__name__)


SUPPORTED_FILE_UPLOAD_SUFFIXES = {
    ".pdf",
    ".docx",
    ".html",
    ".htm",
    ".md",
    ".markdown",
    ".txt",
    ".csv",
    ".xlsx",
}

FILE_UPLOAD_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".html": "text/html",
    ".htm": "text/html",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _resolve_upload_content_type(filename: str, content_type: str | None) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in FILE_UPLOAD_CONTENT_TYPES:
        return FILE_UPLOAD_CONTENT_TYPES[suffix]
    guessed = mimetypes.guess_type(filename)[0]
    return content_type or guessed or "application/octet-stream"


def _validate_upload_source_file(filename: str, content_type: str | None) -> None:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_FILE_UPLOAD_SUFFIXES:
        raise AppError(
            code=INGESTION_FAILED,
            message=(
                "Unsupported file upload type. Supported extensions: "
                + ", ".join(sorted(SUPPORTED_FILE_UPLOAD_SUFFIXES))
            ),
            status_code=400,
        )
    if suffix == ".pdf" and not _is_pdf_upload(filename, content_type):
        raise AppError(
            code=INGESTION_FAILED,
            message="PDF uploads must use a PDF filename or content type.",
            status_code=400,
        )


def _is_pdf_upload(filename: str, content_type: str | None) -> bool:
    return Path(filename).suffix.lower() == ".pdf" or "pdf" in (content_type or "").lower()


def _file_kind_for_upload(filename: str, content_type: str | None) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix:
        return suffix
    normalized = (content_type or "").lower()
    if "wordprocessingml" in normalized:
        return "docx"
    if "spreadsheet" in normalized or "excel" in normalized:
        return "xlsx"
    if "html" in normalized:
        return "html"
    if "csv" in normalized:
        return "csv"
    if "markdown" in normalized:
        return "markdown"
    if "pdf" in normalized:
        return "pdf"
    return "file"


class SourceIngestor(Protocol):
    async def ingest(
        self,
        *,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        settings: WorkspaceSettingsPayload,
        pipeline: DocumentIngestionPipeline,
        store,
    ) -> dict[str, Any]:
        """Run source-type-specific ingestion and return normalized result."""


@dataclass
class TextSourceIngestor:
    storage: LocalStorageAdapter
    asset_repo: SourceAssetRepository

    async def ingest(
        self,
        *,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        settings: WorkspaceSettingsPayload,
        pipeline: DocumentIngestionPipeline,
        store,
    ) -> dict[str, Any]:
        del settings
        if not job["asset_id"]:
            raise AppError(
                code=SOURCE_NOT_FOUND,
                message="Text source is missing its asset reference.",
                status_code=500,
            )
        asset = self.asset_repo.get_by_id(job["asset_id"])
        assert asset is not None
        raw_text = self.storage.read_text(asset["storage_key"])
        candidate = SearchResultCandidate(
            title=source["title"],
            url=f"https://workspace.local/assets/{asset['asset_id']}.txt",
            snippet=raw_text[:280],
            provider="workspace_text",
            source_family_hint="local",
            raw_content=raw_text,
            metadata={
                "content_type": asset["mime_type"] or "text/plain",
                "workspace_id": workspace_id,
                "workspace_source_id": source["workspace_source_id"],
                "asset_id": asset["asset_id"],
                "source_type": source["source_type"],
                "source_locator": source["source_locator"],
                "ingestion_job_id": job["ingestion_job_id"],
                "parser_version": job["parser_version"],
                "chunker_version": job["chunker_version"],
                "raw_content_is_fulltext": True,
            },
        )
        ingestion = pipeline.ingest_candidate(
            candidate,
            store=store,
            source_family="local",
        )
        if ingestion.error or ingestion.document is None:
            raise AppError(
                code=INGESTION_FAILED,
                message=ingestion.error or "Text ingestion failed.",
                status_code=500,
            )
        return {
            "asset_id": asset["asset_id"],
            "document": ingestion.document,
            "chunks": ingestion.chunks,
        }


@dataclass
class FileSourceIngestor:
    storage: LocalStorageAdapter
    asset_repo: SourceAssetRepository

    async def ingest(
        self,
        *,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        settings: WorkspaceSettingsPayload,
        pipeline: DocumentIngestionPipeline,
        store,
    ) -> dict[str, Any]:
        del settings
        if not job["asset_id"]:
            raise AppError(
                code=SOURCE_NOT_FOUND,
                message="File source is missing its asset reference.",
                status_code=500,
            )
        asset = self.asset_repo.get_by_id(job["asset_id"])
        assert asset is not None
        local_path = self.storage.resolve_path(asset["storage_key"])
        filename = asset["original_filename"] or Path(asset["storage_key"]).name
        suffix = Path(filename).suffix.lower().lstrip(".") or "file"
        candidate = SearchResultCandidate(
            title=source["title"],
            url=f"https://workspace.local/assets/{asset['asset_id']}.{suffix}",
            snippet=None,
            provider=f"workspace_{source['source_type']}",
            source_family_hint="local",
            metadata={
                "workspace_id": workspace_id,
                "workspace_source_id": source["workspace_source_id"],
                "asset_id": asset["asset_id"],
                "source_type": source["source_type"],
                "original_filename": asset["original_filename"],
                "source_locator": source["source_locator"],
                "ingestion_job_id": job["ingestion_job_id"],
                "parser_version": job["parser_version"],
                "chunker_version": job["chunker_version"],
            },
        )
        ingestion = pipeline.ingest_local_file(
            candidate,
            local_path=local_path,
            content_type=asset["mime_type"] or "application/pdf",
            store=store,
            source_family="local",
        )
        if ingestion.error or ingestion.document is None:
            raise AppError(
                code=INGESTION_FAILED,
                message=ingestion.error or "File ingestion failed.",
                status_code=500,
            )
        return {
            "asset_id": asset["asset_id"],
            "document": ingestion.document,
            "chunks": ingestion.chunks,
        }


PdfSourceIngestor = FileSourceIngestor


@dataclass
class UrlSourceIngestor:
    asset_repo: SourceAssetRepository

    async def ingest(
        self,
        *,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        settings: WorkspaceSettingsPayload,
        pipeline: DocumentIngestionPipeline,
        store,
    ) -> dict[str, Any]:
        del settings
        requested_url = str(source["source_locator"].get("url") or "").strip()
        if not requested_url:
            raise AppError(
                code=INGESTION_FAILED,
                message="URL source is missing its URL locator.",
                status_code=400,
            )
        candidate = SearchResultCandidate(
            title=source["title"],
            url=requested_url,
            snippet=None,
            provider="workspace_url",
            source_family_hint="web",
            metadata={
                "workspace_id": workspace_id,
                "workspace_source_id": source["workspace_source_id"],
                "source_type": source["source_type"],
                "source_locator": source["source_locator"],
                "ingestion_job_id": job["ingestion_job_id"],
                "parser_version": job["parser_version"],
                "chunker_version": job["chunker_version"],
            },
        )
        ingestion = pipeline.ingest_candidate(
            candidate,
            store=store,
            source_family="web",
        )
        if ingestion.error or ingestion.document is None:
            raise AppError(
                code=INGESTION_FAILED,
                message=ingestion.error or "URL ingestion failed.",
                status_code=500,
            )
        return {
            "document": ingestion.document,
            "chunks": ingestion.chunks,
        }


class IngestionCoordinator:
    def __init__(
        self,
        *,
        access_guard: WorkspaceAccessGuard,
        settings_repo: WorkspaceSettingsVersionRepository,
        source_repo: WorkspaceSourceRepository,
        asset_repo: SourceAssetRepository,
        job_repo: IngestionJobRepository,
        event_repo: IngestionEventRepository,
        storage: LocalStorageAdapter,
        path_resolver: WorkspacePathResolver,
        evidence_factory: WorkspaceEvidenceStoreFactory,
    ) -> None:
        self.access_guard = access_guard
        self.settings_repo = settings_repo
        self.source_repo = source_repo
        self.asset_repo = asset_repo
        self.job_repo = job_repo
        self.event_repo = event_repo
        self.storage = storage
        self.path_resolver = path_resolver
        self.evidence_factory = evidence_factory

    async def execute(self, ingestion_job_id: str) -> dict[str, Any]:
        job = self.job_repo.get_by_id(ingestion_job_id)
        if job is None:
            raise AppError(
                code=INGESTION_JOB_NOT_FOUND,
                message="Ingestion job was not found.",
                status_code=404,
            )
        source = self.source_repo.get_by_id(job["workspace_source_id"])
        if source is None:
            raise AppError(
                code=SOURCE_NOT_FOUND,
                message="Workspace source was not found.",
                status_code=404,
            )
        workspace = self.access_guard.require_mutable_workspace(source["workspace_id"])
        settings_row = self.settings_repo.get_active_for_workspace(workspace["workspace_id"])
        if settings_row is None:
            raise AppError(
                code=WORKSPACE_STORAGE_INCONSISTENT,
                message="Workspace active settings are missing.",
                status_code=500,
            )
        settings = WorkspaceSettingsPayload.model_validate(settings_row["settings"])

        existing_ready_state = {
            "current_asset_id": source["current_asset_id"],
            "document_id": source["document_id"],
            "chunk_count": source["chunk_count"],
            "ingestion_status": source["ingestion_status"],
            "error_code": source["error_code"],
            "error_message": source["error_message"],
        }

        self._append_event(
            ingestion_job_id,
            IngestionEventType.JOB_STARTED.value,
            {"workspace_source_id": source["workspace_source_id"]},
        )
        logger.info(
            "ingestion_started",
            extra={
                "workspace_id": workspace["workspace_id"],
                "workspace_source_id": source["workspace_source_id"],
                "ingestion_job_id": ingestion_job_id,
                "operation": "ingestion_started",
            },
        )
        self.job_repo.update_fields(
            ingestion_job_id,
            fields={
                "status": IngestionJobStatus.RUNNING.value,
                "current_stage": IngestionStage.PARSING.value
                if source["source_type"] != SourceType.URL.value
                else IngestionStage.FETCHING.value,
                "started_at": utc_now_iso(),
                "error_code": None,
                "error_message": None,
            },
        )
        self.source_repo.update_fields(
            source["workspace_source_id"],
            fields={
                "ingestion_status": WorkspaceSourceIngestionStatus.INGESTING.value,
                "error_code": None,
                "error_message": None,
                "updated_at": utc_now_iso(),
            },
        )

        try:
            result = await self._run_ingestion(
                workspace_id=workspace["workspace_id"],
                source=source,
                job=job,
                settings=settings,
            )
            completed_at = utc_now_iso()
            updated_source = self.source_repo.update_fields(
                source["workspace_source_id"],
                fields={
                    "current_asset_id": result["asset_id"],
                    "document_id": result["document_id"],
                    "chunk_count": result["chunk_count"],
                    "ingestion_status": WorkspaceSourceIngestionStatus.READY.value,
                    "error_code": None,
                    "error_message": None,
                    "updated_at": completed_at,
                },
            )
            updated_job = self.job_repo.update_fields(
                ingestion_job_id,
                fields={
                    "asset_id": result["asset_id"],
                    "status": IngestionJobStatus.COMPLETED.value,
                    "current_stage": IngestionStage.COMPLETED.value,
                    "progress_current": result["chunk_count"],
                    "progress_total": result["chunk_count"],
                    "completed_at": completed_at,
                    "error_code": None,
                    "error_message": None,
                },
            )
            self._append_event(
                ingestion_job_id,
                IngestionEventType.DOCUMENT_CREATED.value,
                {
                    "document_id": result["document_id"],
                    "asset_id": result["asset_id"],
                },
            )
            self._append_event(
                ingestion_job_id,
                IngestionEventType.CHUNKS_CREATED.value,
                {"chunk_count": result["chunk_count"]},
            )
            self._append_event(
                ingestion_job_id,
                IngestionEventType.JOB_COMPLETED.value,
                {
                    "workspace_source_id": updated_source["workspace_source_id"],
                    "document_id": result["document_id"],
                    "chunk_count": result["chunk_count"],
                },
            )
            logger.info(
                "ingestion_completed",
                extra={
                    "workspace_id": workspace["workspace_id"],
                    "workspace_source_id": updated_source["workspace_source_id"],
                    "ingestion_job_id": ingestion_job_id,
                    "operation": "ingestion_completed",
                    "chunk_count": result["chunk_count"],
                },
            )
            return {
                "source": updated_source,
                "job": updated_job,
            }
        except Exception as exc:
            completed_at = utc_now_iso()
            safe_error_message = sanitize_exception_message(exc)
            fallback_source_fields = {
                "error_code": INGESTION_FAILED,
                "error_message": safe_error_message,
                "updated_at": completed_at,
            }
            if existing_ready_state["document_id"] or (
                existing_ready_state["chunk_count"] or 0
            ) > 0:
                fallback_source_fields["ingestion_status"] = (
                    WorkspaceSourceIngestionStatus.READY.value
                )
            else:
                fallback_source_fields["ingestion_status"] = (
                    WorkspaceSourceIngestionStatus.FAILED.value
                )
            logger.exception(
                "ingestion_failed",
                extra={
                    "workspace_id": workspace["workspace_id"],
                    "workspace_source_id": source["workspace_source_id"],
                    "ingestion_job_id": ingestion_job_id,
                    "operation": "ingestion_failed",
                },
            )
            self.source_repo.update_fields(
                source["workspace_source_id"],
                fields=fallback_source_fields,
            )
            failed_job = self.job_repo.update_fields(
                ingestion_job_id,
                fields={
                    "status": IngestionJobStatus.FAILED.value,
                    "current_stage": IngestionStage.FAILED.value,
                    "completed_at": completed_at,
                    "error_code": INGESTION_FAILED,
                    "error_message": safe_error_message,
                },
            )
            self._append_event(
                ingestion_job_id,
                IngestionEventType.JOB_FAILED.value,
                {"error": safe_error_message},
            )
            return {
                "source": self.source_repo.get_by_id(source["workspace_source_id"]),
                "job": failed_job,
            }

    async def _run_ingestion(
        self,
        *,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        settings: WorkspaceSettingsPayload,
    ) -> dict[str, Any]:
        store = self.evidence_factory.open(workspace_id)
        trace_dir = self.storage.resolve_path(
            self.path_resolver.workspace_root_key(workspace_id)
        )
        pipeline = self._build_workspace_ingestion_pipeline(
            artifact_dir=trace_dir / "artifacts",
            settings=settings,
        )
        source_type = source["source_type"]
        self._append_event(
            job["ingestion_job_id"],
            IngestionEventType.STAGE_CHANGED.value,
            {
                "stage": IngestionStage.FETCHING.value
                if source_type == SourceType.URL.value
                else IngestionStage.PARSING.value
            },
        )

        ingestor = self._build_source_ingestor(source_type)
        ingestion_result = await ingestor.ingest(
            workspace_id=workspace_id,
            source=source,
            job=job,
            settings=settings,
            pipeline=pipeline,
            store=store,
        )
        asset_id = ingestion_result.get("asset_id")
        document = ingestion_result["document"]
        chunks = ingestion_result["chunks"]
        if source_type == SourceType.URL.value:
            asset_id = self._materialize_url_asset(
                document=document,
                source_type=SourceType.URL.value,
            )
        assert asset_id is not None
        self._enrich_ingested_records(
            store=store,
            workspace_id=workspace_id,
            source=source,
            job=job,
            asset_id=asset_id,
            document=document,
            chunks=chunks,
        )
        return {
            "asset_id": asset_id,
            "document_id": document.document_id,
            "chunk_count": len(chunks),
        }

        raise AppError(
            code=INGESTION_FAILED,
            message=f"Unsupported source type: {source_type}",
            status_code=400,
        )

    def _build_source_ingestor(self, source_type: str) -> SourceIngestor:
        if source_type == SourceType.TEXT.value:
            return TextSourceIngestor(storage=self.storage, asset_repo=self.asset_repo)
        if source_type in {SourceType.PDF.value, SourceType.FILE.value}:
            return FileSourceIngestor(storage=self.storage, asset_repo=self.asset_repo)
        if source_type == SourceType.URL.value:
            return UrlSourceIngestor(asset_repo=self.asset_repo)
        raise AppError(
            code=INGESTION_FAILED,
            message=f"Unsupported source type: {source_type}",
            status_code=400,
        )

    @staticmethod
    def _build_workspace_ingestion_pipeline(
        *,
        artifact_dir: Path,
        settings: WorkspaceSettingsPayload,
    ) -> DocumentIngestionPipeline:
        """Use the same strong ingestion path for reusable workspace sources."""

        ingestion_policy = settings.ingestion_policy
        media_enhancer = None
        if ingestion_policy.enable_vlm_media_enhancement:
            media_enhancer = VlmMediaEnhancer(
                provider=build_vision_model_provider(
                    provider=ingestion_policy.vlm_provider,
                    model=ingestion_policy.vlm_model,
                    base_url=ingestion_policy.vlm_base_url,
                    api_key_env=ingestion_policy.vlm_api_key_env,
                    timeout_seconds=ingestion_policy.vlm_timeout_seconds,
                    temperature=ingestion_policy.vlm_temperature,
                    max_tokens=ingestion_policy.vlm_max_tokens,
                ),
                max_media_blocks=ingestion_policy.vlm_max_media_per_document,
            )

        return DocumentIngestionPipeline(
            artifact_dir=artifact_dir,
            chunker=AdaptiveEvidenceChunker(
                AdaptiveChunkConfig(
                    enable_parent_child_chunks=True,
                    enable_sentence_window_metadata=True,
                    enable_table_aware_chunking=True,
                    enable_media_context=True,
                    enable_child_delimiter_split=True,
                    enable_position_propagation=True,
                )
            ),
            enable_deepdoc_parser=True,
            enable_block_cleaning=True,
            block_cleaning_mode="strong",
            enable_vlm_media_enhancement=ingestion_policy.enable_vlm_media_enhancement,
            media_enhancer=media_enhancer,
        )

    def _materialize_url_asset(self, *, document, source_type: str) -> str:
        raw_bytes: bytes
        original_filename: str | None = None
        mime_type = document.content_type or "text/html"
        if document.raw_path and Path(document.raw_path).exists():
            path = Path(document.raw_path)
            raw_bytes = path.read_bytes()
            original_filename = path.name
        elif document.clean_text_path and Path(document.clean_text_path).exists():
            path = Path(document.clean_text_path)
            raw_bytes = path.read_bytes()
            original_filename = path.name
            mime_type = "text/plain"
        else:
            raise AppError(
                code=SOURCE_ASSET_WRITE_FAILED,
                message="Unable to materialize a URL asset from ingestion output.",
                status_code=500,
            )
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        existing_asset = self.asset_repo.get_by_content_hash(content_hash)
        if existing_asset is not None:
            return existing_asset["asset_id"]
        asset_id = uuid7_str()
        storage_key = self.path_resolver.source_asset_key(asset_id)
        self.storage.write_bytes(storage_key, raw_bytes)
        self.asset_repo.create(
            asset_id=asset_id,
            source_type=source_type,
            content_hash=content_hash,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=len(raw_bytes),
            original_filename=original_filename,
            canonical_url=document.canonical_url,
            acquired_at=utc_now_iso(),
            metadata={"document_id": document.document_id},
            created_at=utc_now_iso(),
        )
        return asset_id

    def _append_event(
        self, ingestion_job_id: str, event_type: str, payload: dict[str, Any]
    ) -> None:
        if event_type == IngestionEventType.STAGE_CHANGED.value:
            logger.info(
                "ingestion_stage_changed",
                extra={
                    "ingestion_job_id": ingestion_job_id,
                    "operation": "ingestion_stage_changed",
                    "stage": payload.get("stage"),
                },
            )
        self.event_repo.create(
            ingestion_event_id=uuid7_str(),
            ingestion_job_id=ingestion_job_id,
            event_type=event_type,
            payload=payload,
            created_at=utc_now_iso(),
        )

    def _enrich_ingested_records(
        self,
        *,
        store,
        workspace_id: str,
        source: dict[str, Any],
        job: dict[str, Any],
        asset_id: str,
        document,
        chunks: list,
    ) -> None:
        document.metadata.update(
            {
                "workspace_id": workspace_id,
                "workspace_source_id": source["workspace_source_id"],
                "asset_id": asset_id,
                "ingestion_job_id": job["ingestion_job_id"],
                "source_type": source["source_type"],
                "source_locator": source["source_locator"],
                "parser_version": job["parser_version"],
                "chunker_version": job["chunker_version"],
            }
        )
        for chunk in chunks:
            chunk.metadata.update(
                {
                    "workspace_id": workspace_id,
                    "workspace_source_id": source["workspace_source_id"],
                    "asset_id": asset_id,
                    "ingestion_job_id": job["ingestion_job_id"],
                    "source_type": source["source_type"],
                    "source_locator": source["source_locator"],
                    "parser_version": job["parser_version"],
                    "chunker_version": job["chunker_version"],
                }
            )
        store.write_document(document)
        store.write_chunks(chunks)


class WorkspaceSourceService:
    def __init__(
        self,
        *,
        access_guard: WorkspaceAccessGuard,
        settings_repo: WorkspaceSettingsVersionRepository,
        source_repo: WorkspaceSourceRepository,
        asset_repo: SourceAssetRepository,
        job_repo: IngestionJobRepository,
        event_repo: IngestionEventRepository,
        storage: LocalStorageAdapter,
        path_resolver: WorkspacePathResolver,
        evidence_factory: WorkspaceEvidenceStoreFactory,
    ) -> None:
        self.access_guard = access_guard
        self.settings_repo = settings_repo
        self.source_repo = source_repo
        self.asset_repo = asset_repo
        self.job_repo = job_repo
        self.event_repo = event_repo
        self.storage = storage
        self.path_resolver = path_resolver
        self.evidence_factory = evidence_factory
        self.coordinator = IngestionCoordinator(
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

    def list_sources(self, workspace_id: str) -> list[dict[str, Any]]:
        context = self._workspace_context(workspace_id)
        return self.source_repo.list_for_workspace(context.workspace_id)

    def get_source(self, workspace_id: str, workspace_source_id: str) -> dict[str, Any]:
        context = self._workspace_context(workspace_id)
        source = self.source_repo.get_by_id(workspace_source_id)
        if source is None or source["workspace_id"] != context.workspace_id:
            raise AppError(
                code=SOURCE_NOT_FOUND,
                message="Workspace source was not found.",
                status_code=404,
            )
        return source

    def delete_source(self, workspace_id: str, workspace_source_id: str) -> dict[str, Any]:
        source = self.get_source(workspace_id, workspace_source_id)
        self.access_guard.require_mutable_workspace(workspace_id)
        if source["business_status"] == WorkspaceSourceBusinessStatus.DELETED.value:
            raise AppError(
                code=SOURCE_ALREADY_DELETED,
                message="Workspace source is already deleted.",
                status_code=409,
            )
        ensure_workspace_source_business_transition(
            source["business_status"],
            WorkspaceSourceBusinessStatus.DELETED.value,
        )
        return self.source_repo.update_fields(
            source["workspace_source_id"],
            fields={
                "business_status": WorkspaceSourceBusinessStatus.DELETED.value,
                "updated_at": utc_now_iso(),
            },
        )

    def create_text_source(
        self,
        workspace_id: str,
        *,
        title: str | None,
        text: str,
    ) -> dict[str, Any]:
        context = self._mutable_workspace_context(workspace_id)
        logger.info(
            "source_create_requested",
            extra={
                "workspace_id": context.workspace_id,
                "source_type": SourceType.TEXT.value,
                "operation": "create_text_source",
            },
        )
        raw_bytes = text.encode("utf-8")
        asset = self._get_or_create_asset(
            source_type=SourceType.TEXT.value,
            raw_bytes=raw_bytes,
            mime_type="text/plain",
            original_filename=None,
            canonical_url=None,
            metadata={"content_length": len(text)},
        )
        source_title = title or text.strip().splitlines()[0][:120] or "Text Source"
        source = self._create_workspace_source(
            workspace_id=context.workspace_id,
            current_asset_id=asset["asset_id"],
            title=source_title,
            source_type=SourceType.TEXT.value,
            source_locator={"display_name": source_title},
        )
        job = self._create_ingestion_job(
            source=source,
            asset_id=asset["asset_id"],
            settings=self._active_settings_for_workspace(context.workspace_id),
        )
        return asyncio.run(self.coordinator.execute(job["ingestion_job_id"]))

    def create_pdf_source(
        self,
        workspace_id: str,
        *,
        filename: str,
        raw_bytes: bytes,
        content_type: str | None,
        title: str | None = None,
    ) -> dict[str, Any]:
        return self.create_file_source(
            workspace_id,
            filename=filename,
            raw_bytes=raw_bytes,
            content_type=content_type,
            title=title,
            source_type=SourceType.PDF.value,
        )

    def create_file_source(
        self,
        workspace_id: str,
        *,
        filename: str,
        raw_bytes: bytes,
        content_type: str | None,
        title: str | None = None,
        source_type: str = SourceType.FILE.value,
    ) -> dict[str, Any]:
        context = self._mutable_workspace_context(workspace_id)
        normalized_filename = filename or "upload"
        resolved_content_type = _resolve_upload_content_type(
            normalized_filename,
            content_type,
        )
        _validate_upload_source_file(
            normalized_filename,
            resolved_content_type,
        )
        if source_type == SourceType.PDF.value and not _is_pdf_upload(
            normalized_filename,
            resolved_content_type,
        ):
            raise AppError(
                code=INGESTION_FAILED,
                message="/sources/pdf only accepts PDF uploads. Use /sources/file for other document types.",
                status_code=400,
            )
        logger.info(
            "source_create_requested",
            extra={
                "workspace_id": context.workspace_id,
                "source_type": source_type,
                "operation": "create_file_source",
            },
        )
        asset = self._get_or_create_asset(
            source_type=source_type,
            raw_bytes=raw_bytes,
            mime_type=resolved_content_type,
            original_filename=normalized_filename,
            canonical_url=None,
            metadata={"upload_source_type": source_type},
        )
        source_title = title or normalized_filename or "File Source"
        source = self._create_workspace_source(
            workspace_id=context.workspace_id,
            current_asset_id=asset["asset_id"],
            title=source_title,
            source_type=source_type,
            source_locator={
                "upload_filename": normalized_filename,
                "content_type": resolved_content_type,
                "file_kind": _file_kind_for_upload(normalized_filename, resolved_content_type),
            },
        )
        job = self._create_ingestion_job(
            source=source,
            asset_id=asset["asset_id"],
            settings=self._active_settings_for_workspace(context.workspace_id),
        )
        return asyncio.run(self.coordinator.execute(job["ingestion_job_id"]))

    def create_url_source(
        self,
        workspace_id: str,
        *,
        url: str,
        title: str | None,
        promotion_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = self._mutable_workspace_context(workspace_id)
        logger.info(
            "source_create_requested",
            extra={
                "workspace_id": context.workspace_id,
                "source_type": SourceType.URL.value,
                "operation": "create_url_source",
            },
        )
        source = self._create_workspace_source(
            workspace_id=context.workspace_id,
            current_asset_id=None,
            title=title or url,
            source_type=SourceType.URL.value,
            source_locator={
                "url": url,
                "display_name": title or url,
                **(
                    {"promotion_metadata": promotion_metadata}
                    if promotion_metadata
                    else {}
                ),
            },
        )
        job = self._create_ingestion_job(
            source=source,
            asset_id=None,
            settings=self._active_settings_for_workspace(context.workspace_id),
        )
        return asyncio.run(self.coordinator.execute(job["ingestion_job_id"]))

    def reingest_source(self, workspace_id: str, workspace_source_id: str) -> dict[str, Any]:
        context = self._mutable_workspace_context(workspace_id)
        source = self.get_source(workspace_id, workspace_source_id)
        settings = self._active_settings_for_workspace(context.workspace_id)
        job = self._create_ingestion_job(
            source=source,
            asset_id=source["current_asset_id"],
            settings=settings,
        )
        return asyncio.run(self.coordinator.execute(job["ingestion_job_id"]))

    def list_jobs(self, workspace_id: str) -> list[dict[str, Any]]:
        context = self._workspace_context(workspace_id)
        return self.job_repo.list_for_workspace(context.workspace_id)

    def get_job(self, workspace_id: str, job_id: str) -> dict[str, Any]:
        context = self._workspace_context(workspace_id)
        job = self.job_repo.get_by_id(job_id)
        if job is None:
            raise AppError(
                code=INGESTION_JOB_NOT_FOUND,
                message="Ingestion job was not found.",
                status_code=404,
            )
        source = self.source_repo.get_by_id(job["workspace_source_id"])
        if source is None or source["workspace_id"] != context.workspace_id:
            raise AppError(
                code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                message="Ingestion job does not belong to the requested workspace.",
                status_code=404,
            )
        return job

    def list_job_events(self, workspace_id: str, job_id: str) -> list[dict[str, Any]]:
        self.get_job(workspace_id, job_id)
        return self.event_repo.list_for_job(job_id)

    def _active_settings_for_workspace(self, workspace_id: str) -> WorkspaceSettingsPayload:
        row = self.settings_repo.get_active_for_workspace(workspace_id)
        if row is None:
            raise AppError(
                code=WORKSPACE_STORAGE_INCONSISTENT,
                message="Workspace active settings are missing.",
                status_code=500,
            )
        return WorkspaceSettingsPayload.model_validate(row["settings"])

    def _workspace_context(self, workspace_id: str) -> WorkspaceContext:
        workspace = self.access_guard.require_workspace(workspace_id)
        return WorkspaceContext(
            workspace_id=workspace["workspace_id"],
            evidence_store_key=self.path_resolver.workspace_evidence_store_key(
                workspace["workspace_id"]
            ),
            source_root_key=self.path_resolver.workspace_source_root_key(
                workspace["workspace_id"]
            ),
            run_root_key=self.path_resolver.workspace_run_root_key(
                workspace["workspace_id"]
            ),
            active_settings_version_id=workspace["active_settings_version_id"],
        )

    def _mutable_workspace_context(self, workspace_id: str) -> WorkspaceContext:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        return WorkspaceContext(
            workspace_id=workspace["workspace_id"],
            evidence_store_key=self.path_resolver.workspace_evidence_store_key(
                workspace["workspace_id"]
            ),
            source_root_key=self.path_resolver.workspace_source_root_key(
                workspace["workspace_id"]
            ),
            run_root_key=self.path_resolver.workspace_run_root_key(
                workspace["workspace_id"]
            ),
            active_settings_version_id=workspace["active_settings_version_id"],
        )

    def _create_workspace_source(
        self,
        *,
        workspace_id: str,
        current_asset_id: str | None,
        title: str,
        source_type: str,
        source_locator: dict[str, Any],
    ) -> dict[str, Any]:
        timestamp = utc_now_iso()
        logger.info(
            "source_created",
            extra={
                "workspace_id": workspace_id,
                "source_type": source_type,
                "operation": "create_workspace_source",
            },
        )
        return self.source_repo.create(
            workspace_source_id=uuid7_str(),
            workspace_id=workspace_id,
            current_asset_id=current_asset_id,
            title=title,
            source_type=source_type,
            source_locator=source_locator,
            ingestion_status=WorkspaceSourceIngestionStatus.PENDING.value,
            business_status=WorkspaceSourceBusinessStatus.ACTIVE.value,
            document_id=None,
            chunk_count=0,
            error_code=None,
            error_message=None,
            created_at=timestamp,
            updated_at=timestamp,
        )

    def _create_ingestion_job(
        self,
        *,
        source: dict[str, Any],
        asset_id: str | None,
        settings: WorkspaceSettingsPayload,
    ) -> dict[str, Any]:
        parser_version = settings.ingestion_policy.parser_profile
        chunker_version = settings.ingestion_policy.chunker_profile
        embedding_profile = settings.ingestion_policy.embedding_profile
        if source["ingestion_status"] == WorkspaceSourceIngestionStatus.INGESTING.value:
            raise AppError(
                code=INGESTION_ALREADY_RUNNING,
                message="Source already has an ingestion job running.",
                status_code=409,
            )
        ensure_workspace_source_ingestion_transition(
            source["ingestion_status"],
            WorkspaceSourceIngestionStatus.QUEUED.value,
        )
        self.source_repo.update_fields(
            source["workspace_source_id"],
            fields={
                "ingestion_status": WorkspaceSourceIngestionStatus.QUEUED.value,
                "updated_at": utc_now_iso(),
            },
        )
        base_key = "|".join(
            [
                source["workspace_source_id"],
                asset_id or source["source_type"],
                parser_version,
                chunker_version,
                embedding_profile,
            ]
        )
        existing_count = len(
            self.job_repo.list_for_workspace_source(source["workspace_source_id"])
        )
        idempotency_key = f"{base_key}|attempt:{existing_count + 1}"
        timestamp = utc_now_iso()
        return self.job_repo.create(
            ingestion_job_id=uuid7_str(),
            workspace_source_id=source["workspace_source_id"],
            asset_id=asset_id,
            status=IngestionJobStatus.QUEUED.value,
            current_stage=IngestionStage.QUEUED.value,
            progress_current=0,
            progress_total=0,
            parser_version=parser_version,
            chunker_version=chunker_version,
            embedding_profile_id=embedding_profile,
            idempotency_key=idempotency_key,
            error_code=None,
            error_message=None,
            created_at=timestamp,
        )

    def _get_or_create_asset(
        self,
        *,
        source_type: str,
        raw_bytes: bytes,
        mime_type: str | None,
        original_filename: str | None,
        canonical_url: str | None,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        existing = self.asset_repo.get_by_content_hash(content_hash)
        if existing is not None:
            return existing
        asset_id = uuid7_str()
        storage_key = self.path_resolver.source_asset_key(asset_id)
        self.storage.write_bytes(storage_key, raw_bytes)
        return self.asset_repo.create(
            asset_id=asset_id,
            source_type=source_type,
            content_hash=content_hash,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=len(raw_bytes),
            original_filename=original_filename,
            canonical_url=canonical_url,
            acquired_at=utc_now_iso(),
            metadata=metadata,
            created_at=utc_now_iso(),
        )
