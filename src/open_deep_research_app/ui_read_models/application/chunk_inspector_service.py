"""Chunk inspector read model for workspace and run evidence stores."""

from __future__ import annotations

import json
from collections import Counter
from hashlib import sha1
from pathlib import Path
from typing import Any

from open_deep_research.evidence.document_models import (
    ChunkScoreRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.ui_read_models.domain.errors import (
    UI_SOURCE_NOT_FOUND,
    cross_workspace_rejected,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ChunkDetailView,
    ChunkDocumentView,
    ChunkListItemView,
    ChunkNeighborsView,
    ChunkQualitySummaryView,
    EvidenceGraphEdgeView,
    EvidenceGraphView,
    PaginationView,
    PdfPageGeometryView,
    RunChunkListView,
    SourceChunkListView,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


class ChunkInspectorService:
    """Build frontend-friendly chunk inspection views."""

    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def list_source_chunks(
        self,
        workspace_id: str,
        workspace_source_id: str,
    ) -> SourceChunkListView:
        source = self._load_source(workspace_id, workspace_source_id)
        document_id = source.get("document_id")
        if not document_id:
            return SourceChunkListView(
                workspace_id=workspace_id,
                workspace_source_id=workspace_source_id,
                document=self._empty_document(source),
                chunks=[],
                summary=ChunkQualitySummaryView(),
            )
        store = self._workspace_store(workspace_id)
        document = store.get_document(str(document_id))
        if document is None:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Source document was not found in the workspace evidence store.",
                status_code=404,
            )
        chunks = store.get_chunks_by_document(document.document_id)
        items = [
            self._chunk_item(chunk, index=index, all_chunks=chunks)
            for index, chunk in enumerate(chunks)
        ]
        return SourceChunkListView(
            workspace_id=workspace_id,
            workspace_source_id=workspace_source_id,
            document=self._document_view(document, source, chunk_count=len(chunks)),
            chunks=items,
            summary=self._summary(chunks, items),
        )

    def get_source_chunk_detail(
        self,
        workspace_id: str,
        workspace_source_id: str,
        chunk_id: str,
    ) -> ChunkDetailView:
        source = self._load_source(workspace_id, workspace_source_id)
        document_id = source.get("document_id")
        if not document_id:
            raise AppError(
                code="CHUNK_NOT_FOUND",
                message="Source has no indexed document.",
                status_code=404,
            )
        store = self._workspace_store(workspace_id)
        chunk = store.get_chunk(chunk_id)
        if chunk is None or chunk.document_id != str(document_id):
            raise AppError(
                code="CHUNK_NOT_FOUND",
                message="Evidence chunk was not found for this source.",
                status_code=404,
            )
        document = store.get_document(chunk.document_id)
        if document is None:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Source document was not found in the workspace evidence store.",
                status_code=404,
            )
        chunks = store.get_chunks_by_document(document.document_id)
        index_by_id = {candidate.chunk_id: idx for idx, candidate in enumerate(chunks)}
        index = index_by_id.get(chunk.chunk_id, 0)
        item = self._chunk_item(chunk, index=index, all_chunks=chunks)
        return ChunkDetailView(
            workspace_id=workspace_id,
            workspace_source_id=workspace_source_id,
            chunk=item,
            document=self._document_view(document, source, chunk_count=len(chunks)),
            text=chunk.text,
            markdown=self._markdown_payload(chunk),
            structured_payload=self._structured_payload(chunk),
            neighbors=self._neighbors(chunk, chunks),
            metadata=chunk.metadata,
        )

    def list_run_chunks(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> RunChunkListView:
        limit = max(1, min(200, int(limit or 50)))
        offset = max(0, int(offset or 0))
        attempt = self._load_run_attempt(workspace_id, run_id)
        store = EvidenceStore(str(attempt["evidence_store_path"]))
        chunks = store.list_chunks()
        scores = store.get_chunk_scores_for_run(run_id)
        supports = store.get_claim_supports_for_run(run_id)
        citation_usage = self._run_citation_usage(workspace_id, run_id)
        usage = self._run_usage(
            scores=scores,
            supports=supports,
            citation_usage=citation_usage,
        )
        all_items = [
            self._chunk_item(
                chunk,
                index=index,
                all_chunks=chunks,
                usage=usage.get(chunk.chunk_id),
            )
            for index, chunk in enumerate(chunks)
        ]
        items = all_items[offset:offset + limit]
        return RunChunkListView(
            workspace_id=workspace_id,
            run_id=run_id,
            attempt_id=str(attempt.get("attempt_id") or ""),
            evidence_store_path=str(attempt.get("evidence_store_path") or ""),
            chunks=items,
            summary=self._summary(chunks, all_items),
            document_count=len({chunk.document_id for chunk in chunks}),
            pagination=PaginationView(
                limit=limit,
                offset=offset,
                total=len(chunks),
                has_more=offset + limit < len(chunks),
            ),
        )

    def get_run_chunk_detail(
        self,
        workspace_id: str,
        run_id: str,
        chunk_id: str,
    ) -> ChunkDetailView:
        attempt = self._load_run_attempt(workspace_id, run_id)
        store = EvidenceStore(str(attempt["evidence_store_path"]))
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            raise AppError(
                code="CHUNK_NOT_FOUND",
                message="Evidence chunk was not found for this research run.",
                status_code=404,
            )
        document = store.get_document(chunk.document_id)
        if document is None:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Run evidence document was not found.",
                status_code=404,
            )
        chunks = store.get_chunks_by_document(document.document_id)
        usage = self._run_usage(
            scores=store.get_chunk_scores_for_run(run_id),
            supports=store.get_claim_supports_for_run(run_id),
            citation_usage=self._run_citation_usage(workspace_id, run_id),
        )
        scores = store.get_chunk_scores_for_run(run_id)
        supports = store.get_claim_supports_for_run(run_id)
        citation_usage = self._run_citation_usage(workspace_id, run_id)
        index_by_id = {candidate.chunk_id: idx for idx, candidate in enumerate(chunks)}
        item = self._chunk_item(
            chunk,
            index=index_by_id.get(chunk.chunk_id, 0),
            all_chunks=chunks,
            usage=usage.get(chunk.chunk_id),
        )
        chunk_usage = usage.get(chunk.chunk_id, {})
        return ChunkDetailView(
            workspace_id=workspace_id,
            workspace_source_id=self._workspace_source_id(chunk, document),
            chunk=item,
            document=self._document_view(
                document,
                self._source_stub_from_document(document),
                chunk_count=len(chunks),
            ),
            text=chunk.text,
            markdown=self._markdown_payload(chunk),
            structured_payload=self._structured_payload(chunk),
            neighbors=self._neighbors(chunk, chunks),
            metadata={
                **chunk.metadata,
                "run_usage": chunk_usage,
                "chunk_flow": self._run_chunk_flow(
                    run_id=run_id,
                    chunk=chunk,
                    document=document,
                    chunk_index=index_by_id.get(chunk.chunk_id, 0),
                    all_chunks=chunks,
                    scores=scores,
                    supports=supports,
                    citation_usage=citation_usage,
                    usage=chunk_usage,
                    store=store,
                ),
                "attempt_id": attempt.get("attempt_id"),
            },
        )

    def get_source_document_page_image(
        self,
        workspace_id: str,
        workspace_source_id: str,
        document_id: str,
        page_num: int,
    ) -> Path:
        if page_num < 1:
            raise AppError(
                code="INVALID_PAGE_NUMBER",
                message="Page number must be 1 or greater.",
                status_code=400,
            )
        source = self._load_source(workspace_id, workspace_source_id)
        if str(source.get("document_id") or "") != document_id:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Document does not belong to this source.",
                status_code=404,
            )
        asset_id = source.get("current_asset_id")
        if not asset_id:
            raise AppError(
                code="SOURCE_ASSET_NOT_FOUND",
                message="Source has no original asset for page rendering.",
                status_code=404,
            )
        pdf_path = self._source_asset_pdf_path(str(asset_id))
        return self._render_pdf_page_image(pdf_path, page_num)

    def get_source_document_page_geometry(
        self,
        workspace_id: str,
        workspace_source_id: str,
        document_id: str,
        page_num: int,
    ) -> PdfPageGeometryView:
        if page_num < 1:
            raise AppError(
                code="INVALID_PAGE_NUMBER",
                message="Page number must be 1 or greater.",
                status_code=400,
            )
        source = self._load_source(workspace_id, workspace_source_id)
        if str(source.get("document_id") or "") != document_id:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Document does not belong to this source.",
                status_code=404,
            )
        asset_id = source.get("current_asset_id")
        if not asset_id:
            raise AppError(
                code="SOURCE_ASSET_NOT_FOUND",
                message="Source has no original asset for page geometry.",
                status_code=404,
            )
        pdf_path = self._source_asset_pdf_path(str(asset_id))
        return self._pdf_page_geometry(pdf_path, page_num)

    def get_run_document_page_image(
        self,
        workspace_id: str,
        run_id: str,
        document_id: str,
        page_num: int,
    ) -> Path:
        if page_num < 1:
            raise AppError(
                code="INVALID_PAGE_NUMBER",
                message="Page number must be 1 or greater.",
                status_code=400,
            )
        attempt = self._load_run_attempt(workspace_id, run_id)
        store = EvidenceStore(str(attempt["evidence_store_path"]))
        document = store.get_document(document_id)
        if document is None:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Run evidence document was not found.",
                status_code=404,
            )
        pdf_path = self._run_document_pdf_path(document)
        return self._render_pdf_page_image(pdf_path, page_num)

    def get_run_document_page_geometry(
        self,
        workspace_id: str,
        run_id: str,
        document_id: str,
        page_num: int,
    ) -> PdfPageGeometryView:
        if page_num < 1:
            raise AppError(
                code="INVALID_PAGE_NUMBER",
                message="Page number must be 1 or greater.",
                status_code=400,
            )
        attempt = self._load_run_attempt(workspace_id, run_id)
        store = EvidenceStore(str(attempt["evidence_store_path"]))
        document = store.get_document(document_id)
        if document is None:
            raise AppError(
                code="CHUNK_DOCUMENT_NOT_FOUND",
                message="Run evidence document was not found.",
                status_code=404,
            )
        pdf_path = self._run_document_pdf_path(document)
        return self._pdf_page_geometry(pdf_path, page_num)

    def build_run_chunk_graph(
        self,
        workspace_id: str,
        run_id: str,
        *,
        focus: str,
        focus_id: str,
    ) -> EvidenceGraphView:
        attempt = self._load_run_attempt(workspace_id, run_id)
        store = EvidenceStore(str(attempt["evidence_store_path"]))
        chunks = store.list_chunks()
        documents = {document.document_id: document for document in store.list_documents()}
        scores = store.get_chunk_scores_for_run(run_id)
        supports = store.get_claim_supports_for_run(run_id)
        citation_usage = self._run_citation_usage(workspace_id, run_id)
        focus = (focus or "chunk").strip().lower()
        focus_id = str(focus_id or "").strip()
        if not focus_id:
            raise AppError(
                code="CHUNK_GRAPH_FOCUS_REQUIRED",
                message="Chunk graph focus id is required.",
                status_code=400,
            )

        candidate_edges: list[EvidenceGraphEdgeView] = []

        def add_edge(
            relation: str,
            from_type: str,
            from_id: str | None,
            to_type: str,
            to_id: str | None,
            metadata: dict[str, Any] | None = None,
        ) -> None:
            source_id = str(from_id or "").strip()
            target_id = str(to_id or "").strip()
            if not source_id or not target_id:
                return
            edge_key = "|".join([relation, from_type, source_id, to_type, target_id])
            candidate_edges.append(
                EvidenceGraphEdgeView(
                    edge_id="edge:" + sha1(edge_key.encode("utf-8")).hexdigest()[:16],
                    relation=relation,
                    from_type=from_type,
                    from_id=source_id,
                    to_type=to_type,
                    to_id=target_id,
                    metadata=metadata or {},
                )
            )

        for chunk in chunks:
            document = documents.get(chunk.document_id)
            add_edge(
                "document_has_chunk",
                "document",
                chunk.document_id,
                "chunk",
                chunk.chunk_id,
                {"title": document.title if document else None},
            )
            metadata = chunk.metadata or {}
            workspace_source_id = (
                metadata.get("workspace_source_id")
                or (document.metadata.get("workspace_source_id") if document else None)
            )
            run_source_id = (
                metadata.get("run_source_id")
                or (document.metadata.get("run_source_id") if document else None)
            )
            source_id = run_source_id or workspace_source_id
            if source_id:
                add_edge(
                    "source_has_document",
                    "source",
                    str(source_id),
                    "document",
                    chunk.document_id,
                    {"title": document.title if document else None},
                )
        for score in scores:
            if score.event_id:
                add_edge(
                    "retrieval_hit_chunk",
                    "retrieval_event",
                    score.event_id,
                    "chunk",
                    score.chunk_id,
                    {
                        "task_id": score.task_id,
                        "final_score": score.final_score,
                        "final_rank": score.final_rank,
                        "ranking_profile": score.ranking_profile,
                        "selected_for_writer": score.selected_for_writer,
                    },
                )
            if score.task_id:
                add_edge(
                    "task_used_chunk",
                    "task",
                    score.task_id,
                    "chunk",
                    score.chunk_id,
                    {
                        "final_score": score.final_score,
                        "ranking_profile": score.ranking_profile,
                        "selected_for_writer": score.selected_for_writer,
                    },
                )
        for support in supports:
            add_edge(
                "claim_supported_by_chunk",
                "claim",
                support.claim_id,
                "chunk",
                support.chunk_id,
                {
                    "support_label": support.support_label,
                    "support_score": support.support_score,
                    "binding_method": support.binding_method,
                },
            )
        for chunk_id, citation_keys in citation_usage.items():
            for citation_key in citation_keys:
                add_edge(
                    "citation_points_to_chunk",
                    "citation",
                    citation_key,
                    "chunk",
                    chunk_id,
                )

        focus_edges = [
            edge
            for edge in self._dedupe_edges(candidate_edges)
            if self._edge_matches_focus(edge, focus, focus_id)
        ]
        nodes = {
            (edge.from_type, edge.from_id)
            for edge in focus_edges
        } | {
            (edge.to_type, edge.to_id)
            for edge in focus_edges
        }
        relation_counts = Counter(edge.relation for edge in focus_edges)
        node_type_counts = Counter(node_type for node_type, _ in nodes)
        warnings = []
        if not focus_edges:
            warnings.append(f"no_edges_for_{focus}:{focus_id}")
        return EvidenceGraphView(
            node_count=len(nodes),
            edge_count=len(focus_edges),
            relation_counts=dict(sorted(relation_counts.items())),
            node_type_counts=dict(sorted(node_type_counts.items())),
            edges=focus_edges,
            warnings=warnings,
        )

    def _load_source(self, workspace_id: str, workspace_source_id: str) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM workspace_sources WHERE workspace_source_id = ?",
                (workspace_source_id,),
            ).fetchone()
        if row is None:
            raise AppError(
                code=UI_SOURCE_NOT_FOUND,
                message="Source not found.",
                status_code=404,
            )
        source = dict(row)
        if source.get("workspace_id") != workspace_id:
            raise cross_workspace_rejected()
        return source

    def _load_run_attempt(self, workspace_id: str, run_id: str) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            run = conn.execute(
                "SELECT * FROM research_runs WHERE research_run_id = ?",
                (run_id,),
            ).fetchone()
            if run is None:
                raise AppError(
                    code="RESEARCH_RUN_NOT_FOUND",
                    message="Research run was not found.",
                    status_code=404,
                )
            run_dict = dict(run)
            if run_dict.get("workspace_id") != workspace_id:
                raise cross_workspace_rejected()
            attempt_id = run_dict.get("current_attempt_id")
            if attempt_id:
                attempt = conn.execute(
                    "SELECT * FROM research_attempts WHERE attempt_id = ?",
                    (attempt_id,),
                ).fetchone()
            else:
                attempt = conn.execute(
                    """
                    SELECT * FROM research_attempts
                    WHERE research_run_id = ?
                    ORDER BY attempt_number DESC
                    LIMIT 1
                    """,
                    (run_id,),
                ).fetchone()
        if attempt is None:
            raise AppError(
                code="RESEARCH_ATTEMPT_NOT_FOUND",
                message="Research run has no attempt to inspect.",
                status_code=404,
            )
        payload = dict(attempt)
        if not payload.get("evidence_store_path"):
            raise AppError(
                code="EVIDENCE_STORE_UNAVAILABLE",
                message="Research attempt has no evidence store path.",
                status_code=404,
            )
        return payload

    def _source_asset_pdf_path(self, asset_id: str) -> Path:
        with get_connection(self._db_path) as conn:
            asset = conn.execute(
                "SELECT storage_key, mime_type, original_filename FROM source_assets WHERE asset_id = ?",
                (asset_id,),
            ).fetchone()
        if asset is None:
            raise AppError(
                code="SOURCE_ASSET_NOT_FOUND",
                message="Source asset was not found.",
                status_code=404,
            )
        mime_type = str(asset["mime_type"] or "")
        original_filename = str(asset["original_filename"] or "")
        if "pdf" not in mime_type.lower() and not original_filename.lower().endswith(".pdf"):
            raise AppError(
                code="SOURCE_ASSET_NOT_PDF",
                message="Source asset is not a PDF document.",
                status_code=415,
            )
        storage = LocalStorageAdapter(get_data_dir())
        path = storage.resolve_path(str(asset["storage_key"]))
        if not path.exists():
            raise AppError(
                code="SOURCE_ASSET_NOT_FOUND",
                message="Source asset file was not found.",
                status_code=404,
            )
        return path

    def _run_document_pdf_path(self, document: DocumentRecord) -> Path:
        raw_path = Path(document.raw_path).expanduser() if document.raw_path else None
        if raw_path and raw_path.exists():
            return raw_path
        source_asset_id = self._first_str(
            document.metadata.get("source_asset_id"),
            document.metadata.get("asset_id"),
            document.metadata.get("source_locator", {}).get("asset_id")
            if isinstance(document.metadata.get("source_locator"), dict)
            else None,
        )
        if source_asset_id:
            return self._source_asset_pdf_path(source_asset_id)
        raise AppError(
            code="DOCUMENT_PDF_NOT_FOUND",
            message="Run evidence document has no renderable PDF source.",
            status_code=404,
        )

    @staticmethod
    def _render_pdf_page_image(pdf_path: Path, page_num: int) -> Path:
        import fitz

        cache_root = get_data_dir() / "ui-cache" / "pdf-pages"
        cache_root.mkdir(parents=True, exist_ok=True)
        stat = pdf_path.stat()
        cache_input = f"{pdf_path.resolve()}:{stat.st_mtime_ns}:{stat.st_size}:{page_num}"
        cache_key = sha1(cache_input.encode()).hexdigest()
        target = cache_root / f"{cache_key}.png"
        if target.exists():
            return target
        try:
            document = fitz.open(pdf_path)
            try:
                if page_num > document.page_count:
                    raise AppError(
                        code="PDF_PAGE_NOT_FOUND",
                        message="PDF page number is outside the document.",
                        status_code=404,
                    )
                page = document.load_page(page_num - 1)
                pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
                pixmap.save(str(target))
            finally:
                document.close()
        except AppError:
            raise
        except Exception as exc:
            raise AppError(
                code="PDF_RENDER_FAILED",
                message="PDF page could not be rendered.",
                status_code=422,
            ) from exc
        return target

    @staticmethod
    def _pdf_page_geometry(pdf_path: Path, page_num: int) -> PdfPageGeometryView:
        import fitz

        try:
            document = fitz.open(pdf_path)
            try:
                if page_num > document.page_count:
                    raise AppError(
                        code="PDF_PAGE_NOT_FOUND",
                        message="PDF page number is outside the document.",
                        status_code=404,
                    )
                page = document.load_page(page_num - 1)
                return PdfPageGeometryView(
                    page_num=page_num,
                    page_width=float(page.rect.width),
                    page_height=float(page.rect.height),
                    render_scale=1.5,
                )
            finally:
                document.close()
        except AppError:
            raise
        except Exception as exc:
            raise AppError(
                code="PDF_RENDER_FAILED",
                message="PDF page geometry could not be read.",
                status_code=422,
            ) from exc

    @staticmethod
    def _workspace_store(workspace_id: str):
        storage = LocalStorageAdapter(get_data_dir())
        evidence_factory = WorkspaceEvidenceStoreFactory(
            storage=storage,
            path_resolver=WorkspacePathResolver(),
        )
        health = evidence_factory.health_check(workspace_id)
        if not health.exists or not health.readable:
            raise AppError(
                code="EVIDENCE_STORE_UNAVAILABLE",
                message="Workspace evidence store is unavailable.",
                status_code=404,
            )
        return evidence_factory.open(workspace_id)

    @staticmethod
    def _empty_document(source: dict[str, Any]) -> ChunkDocumentView:
        return ChunkDocumentView(
            document_id=str(source.get("document_id") or ""),
            title=str(source.get("title") or ""),
            source_type=str(source.get("source_type") or ""),
            chunk_count=0,
        )

    def _document_view(
        self,
        document: DocumentRecord,
        source: dict[str, Any],
        *,
        chunk_count: int,
    ) -> ChunkDocumentView:
        locator = self._json_dict(source.get("source_locator_json"))
        return ChunkDocumentView(
            document_id=document.document_id,
            title=document.title or str(source.get("title") or ""),
            source_type=str(source.get("source_type") or ""),
            file_kind=self._first_str(
                locator.get("file_kind"),
                document.metadata.get("file_kind"),
                document.metadata.get("source_locator", {}).get("file_kind")
                if isinstance(document.metadata.get("source_locator"), dict)
                else None,
            ),
            content_type=document.content_type or locator.get("content_type"),
            source_family=document.source_family,
            source_url=document.canonical_url or document.original_url,
            chunk_count=chunk_count,
            citation_safe=document.citation_safe,
            metadata={
                "source_locator": locator,
                "document": document.metadata,
                "domain": document.domain,
                "parser_version": document.parser_version,
                "raw_path": document.raw_path,
                "clean_text_path": document.clean_text_path,
            },
        )

    def _chunk_item(
        self,
        chunk: EvidenceChunkRecord,
        *,
        index: int,
        all_chunks: list[EvidenceChunkRecord],
        usage: dict[str, Any] | None = None,
    ) -> ChunkListItemView:
        metadata = chunk.metadata or {}
        block_types = self._string_list(
            metadata.get("block_types")
            or metadata.get("block_type")
            or metadata.get("block_type_counts")
        )
        layout_types = self._string_list(
            metadata.get("layout_types")
            or metadata.get("layout_type")
            or metadata.get("layout_type_counts")
        )
        section_path = self._string_list(
            metadata.get("section_path") or metadata.get("heading_path")
        )
        positions = self._positions(metadata)
        page_range = self._page_range(chunk, metadata, positions)
        structured = self._structured_payload(chunk)
        has_table = bool(
            structured.get("table")
            or "table" in block_types
            or "table" in layout_types
            or metadata.get("table")
        )
        has_visual = bool(
            structured.get("visual")
            or metadata.get("image_ref")
            or metadata.get("media.visual_payload")
            or "image" in block_types
            or "figure" in layout_types
        )
        has_equation = bool(
            structured.get("equation")
            or "equation" in block_types
            or "equation" in layout_types
        )
        has_code = bool("code" in block_types or metadata.get("code_language"))
        flags = self._quality_flags(
            chunk,
            section_path=section_path,
            positions=positions,
            has_table=has_table,
            has_visual=has_visual,
            has_equation=has_equation,
        )
        return ChunkListItemView(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            chunk_index=index,
            text_preview=self._preview(chunk.text),
            token_count=chunk.token_count,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
            page_num=chunk.page_num,
            page_range=page_range,
            section_title=chunk.section_title,
            section_path=section_path,
            block_types=block_types,
            layout_types=layout_types,
            has_table=has_table,
            has_visual=has_visual,
            has_equation=has_equation,
            has_code=has_code,
            quality_flags=flags,
            positions=positions,
            retrieval_routes=self._string_list((usage or {}).get("retrieval_routes")),
            task_ids=self._string_list((usage or {}).get("task_ids")),
            claim_ids=self._string_list((usage or {}).get("claim_ids")),
            citation_keys=self._string_list((usage or {}).get("citation_keys")),
            support_labels=self._string_list((usage or {}).get("support_labels")),
            final_score=(usage or {}).get("final_score"),
            selected_for_writer=bool((usage or {}).get("selected_for_writer")),
            verified=bool((usage or {}).get("verified")),
            metadata={
                "parent_chunk_id": metadata.get("parent_chunk_id"),
                "child_chunk_ids": metadata.get("child_chunk_ids", []),
                "chunk_hash": chunk.chunk_hash,
                "created_at": chunk.created_at,
                "metadata_keys": sorted(metadata.keys()),
                "sibling_count": max(len(all_chunks) - 1, 0),
            },
        )

    @staticmethod
    def _workspace_source_id(
        chunk: EvidenceChunkRecord,
        document: DocumentRecord,
    ) -> str | None:
        value = (
            chunk.metadata.get("workspace_source_id")
            or document.metadata.get("workspace_source_id")
        )
        return str(value) if value else None

    @staticmethod
    def _source_stub_from_document(document: DocumentRecord) -> dict[str, Any]:
        metadata = document.metadata or {}
        return {
            "title": document.title,
            "source_type": metadata.get("source_type") or document.source_family,
            "source_locator_json": metadata.get("source_locator") or {},
        }

    @staticmethod
    def _run_usage(
        *,
        scores: list[ChunkScoreRecord],
        supports: list[ClaimSupportRecord],
        citation_usage: dict[str, set[str]] | None = None,
    ) -> dict[str, dict[str, Any]]:
        usage: dict[str, dict[str, Any]] = {}
        for score in scores:
            item = usage.setdefault(
                score.chunk_id,
                {
                    "retrieval_routes": set(),
                    "task_ids": set(),
                    "claim_ids": set(),
                    "citation_keys": set(),
                    "support_labels": set(),
                    "final_score": None,
                    "selected_for_writer": False,
                    "verified": False,
                },
            )
            if score.ranking_profile:
                item["retrieval_routes"].add(score.ranking_profile)
            if score.normalization_method:
                item["retrieval_routes"].add(score.normalization_method)
            if score.task_id:
                item["task_ids"].add(score.task_id)
            if score.final_score and (
                item["final_score"] is None or score.final_score > item["final_score"]
            ):
                item["final_score"] = score.final_score
            item["selected_for_writer"] = bool(
                item["selected_for_writer"] or score.selected_for_writer
            )
        for support in supports:
            item = usage.setdefault(
                support.chunk_id,
                {
                    "retrieval_routes": set(),
                    "task_ids": set(),
                    "claim_ids": set(),
                    "citation_keys": set(),
                    "support_labels": set(),
                    "final_score": None,
                    "selected_for_writer": False,
                    "verified": False,
                },
            )
            item["claim_ids"].add(support.claim_id)
            item["support_labels"].add(support.support_label)
            item["verified"] = True
        for chunk_id, citation_keys in (citation_usage or {}).items():
            item = usage.setdefault(
                chunk_id,
                {
                    "retrieval_routes": set(),
                    "task_ids": set(),
                    "claim_ids": set(),
                    "citation_keys": set(),
                    "support_labels": set(),
                    "final_score": None,
                    "selected_for_writer": False,
                    "verified": False,
                },
            )
            item["citation_keys"].update(citation_keys)
        return {
            chunk_id: {
                **item,
                "retrieval_routes": sorted(item["retrieval_routes"]),
                "task_ids": sorted(item["task_ids"]),
                "claim_ids": sorted(item["claim_ids"]),
                "citation_keys": sorted(item["citation_keys"]),
                "support_labels": sorted(item["support_labels"]),
            }
            for chunk_id, item in usage.items()
        }

    def _run_citation_usage(self, workspace_id: str, run_id: str) -> dict[str, set[str]]:
        with get_connection(self._db_path) as conn:
            table_exists = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='report_citation_graph_items'"
            ).fetchone()
            if table_exists is None:
                return {}
            rows = conn.execute(
                """
                SELECT citation_key, chunk_ids_json
                FROM report_citation_graph_items
                WHERE workspace_id = ? AND root_run_id = ?
                """,
                (workspace_id, run_id),
            ).fetchall()
        usage: dict[str, set[str]] = {}
        for row in rows:
            citation_key = str(row["citation_key"] or "")
            if not citation_key:
                continue
            for chunk_id in self._json_list(row["chunk_ids_json"]):
                usage.setdefault(chunk_id, set()).add(citation_key)
        return usage

    def _run_chunk_flow(
        self,
        *,
        run_id: str,
        chunk: EvidenceChunkRecord,
        document: DocumentRecord,
        chunk_index: int,
        all_chunks: list[EvidenceChunkRecord],
        scores: list[ChunkScoreRecord],
        supports: list[ClaimSupportRecord],
        citation_usage: dict[str, set[str]],
        usage: dict[str, Any],
        store: EvidenceStore,
    ) -> dict[str, Any]:
        metadata = chunk.metadata or {}
        retrieval_events = {
            str(event.get("event_id") or ""): event
            for event in store.export_rag_trace(run_id).get("retrieval_events", [])
            if event.get("event_id")
        }
        chunk_scores = [
            score for score in scores if score.chunk_id == chunk.chunk_id
        ]
        chunk_supports = [
            support for support in supports if support.chunk_id == chunk.chunk_id
        ]
        retrieval_hits = []
        highlight_terms: set[str] = set()
        for score in sorted(
            chunk_scores,
            key=lambda item: (
                item.final_rank is None,
                item.final_rank if item.final_rank is not None else 999999,
                -float(item.final_score or 0.0),
            ),
        ):
            event = retrieval_events.get(str(score.event_id or ""))
            query = str(event.get("query") or "") if event else ""
            highlight_terms.update(self._highlight_terms(query))
            retrieval_hits.append(
                {
                    "score_id": score.score_id,
                    "event_id": score.event_id,
                    "task_id": score.task_id,
                    "query": query,
                    "provider": event.get("provider") if event else None,
                    "final_score": score.final_score,
                    "final_rank": score.final_rank,
                    "selected_stage": score.selected_stage,
                    "selected_for_writer": score.selected_for_writer,
                    "ranking_profile": score.ranking_profile,
                    "normalization_method": score.normalization_method,
                    "bm25_score": score.bm25_score,
                    "embedding_score": score.embedding_score,
                    "embedding_provider": score.embedding_provider,
                    "embedding_is_mock": score.embedding_is_mock,
                    "score_components": score.score_components,
                }
            )
        claim_bindings = [
            {
                "claim_id": support.claim_id,
                "support_label": support.support_label,
                "support_score": support.support_score,
                "binding_method": support.binding_method,
                "repair_round": support.repair_round,
                "rationale": support.rationale,
            }
            for support in chunk_supports
        ]
        citations = sorted(citation_usage.get(chunk.chunk_id, set()))
        for citation in citations:
            highlight_terms.add(citation)
        block_types = self._string_list(
            metadata.get("block_types")
            or metadata.get("block_type")
            or metadata.get("block_type_counts")
        )
        layout_types = self._string_list(
            metadata.get("layout_types")
            or metadata.get("layout_type")
            or metadata.get("layout_type_counts")
        )
        neighbors = self._neighbors(chunk, all_chunks)
        return {
            "schema_version": "agentx_chunk_flow_v1",
            "source_block": {
                "document_id": document.document_id,
                "document_title": document.title,
                "source_family": document.source_family,
                "source_url": document.canonical_url or document.original_url,
                "block_types": block_types,
                "layout_types": layout_types,
                "section_title": chunk.section_title,
                "section_path": self._string_list(
                    metadata.get("section_path") or metadata.get("heading_path")
                ),
                "page_num": chunk.page_num,
                "page_range": self._page_range(
                    chunk, metadata, self._positions(metadata)
                ),
                "positions": self._positions(metadata),
            },
            "chunk_node": {
                "chunk_id": chunk.chunk_id,
                "chunk_index": chunk_index,
                "token_count": chunk.token_count,
                "char_start": chunk.char_start,
                "char_end": chunk.char_end,
                "parent_chunk_id": metadata.get("parent_chunk_id"),
                "child_chunk_ids": metadata.get("child_chunk_ids", []),
                "previous_chunk_id": neighbors.previous_chunk_id,
                "next_chunk_id": neighbors.next_chunk_id,
                "quality_flags": self._quality_flags(
                    chunk,
                    section_path=self._string_list(
                        metadata.get("section_path") or metadata.get("heading_path")
                    ),
                    positions=self._positions(metadata),
                    has_table=bool("table" in block_types or "table" in layout_types),
                    has_visual=bool("image" in block_types or "figure" in layout_types),
                    has_equation=bool(
                        "equation" in block_types or "equation" in layout_types
                    ),
                ),
            },
            "retrieval_hits": retrieval_hits,
            "claim_bindings": claim_bindings,
            "citations": citations,
            "writer_usage": {
                "selected_for_writer": bool(usage.get("selected_for_writer")),
                "final_score": usage.get("final_score"),
                "retrieval_routes": self._string_list(usage.get("retrieval_routes")),
                "task_ids": self._string_list(usage.get("task_ids")),
            },
            "highlight_terms": sorted(highlight_terms)[:24],
        }

    @staticmethod
    def _highlight_terms(query: str) -> set[str]:
        import re

        terms: set[str] = set()
        normalized = re.sub(r"[，。；：、！？（）【】《》“”‘’/\\-]", " ", query)
        for raw in normalized.split():
            term = raw.strip(".,;:!?()[]{}\"'`").lower()
            if len(term) < 4 or len(term) > 32:
                continue
            if term in {"what", "when", "where", "with", "from", "that", "this", "into"}:
                continue
            terms.add(term)
        return terms

    @staticmethod
    def _dedupe_edges(edges: list[EvidenceGraphEdgeView]) -> list[EvidenceGraphEdgeView]:
        seen: set[tuple[str, str, str, str, str]] = set()
        deduped: list[EvidenceGraphEdgeView] = []
        for edge in edges:
            key = (edge.relation, edge.from_type, edge.from_id, edge.to_type, edge.to_id)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(edge)
        return deduped

    @staticmethod
    def _edge_matches_focus(edge: EvidenceGraphEdgeView, focus: str, focus_id: str) -> bool:
        aliases = {
            "source": {"source", "run_source", "workspace_source"},
            "document": {"document", "doc"},
            "chunk": {"chunk", "evidence_chunk"},
            "task": {"task", "dag_task"},
            "claim": {"claim"},
            "citation": {"citation"},
        }
        types = aliases.get(focus, {focus})
        return (
            (edge.from_type in types and edge.from_id == focus_id)
            or (edge.to_type in types and edge.to_id == focus_id)
        )

    @staticmethod
    def _preview(text: str, limit: int = 700) -> str:
        normalized = " ".join((text or "").split())
        if len(normalized) <= limit:
            return normalized
        return normalized[: limit - 1].rstrip() + "…"

    @staticmethod
    def _json_dict(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if not value:
            return {}
        import json

        try:
            parsed = json.loads(str(value))
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _json_list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item) for item in value if item is not None]
        if not value:
            return []
        try:
            parsed = json.loads(str(value))
        except json.JSONDecodeError:
            return []
        if isinstance(parsed, list):
            return [str(item) for item in parsed if item is not None]
        return []

    @staticmethod
    def _first_str(*values: Any) -> str | None:
        for value in values:
            if value:
                return str(value)
        return None

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, dict):
            return sorted(str(key) for key, count in value.items() if count)
        if isinstance(value, list):
            return [str(item) for item in value if item is not None]
        return [str(value)]

    @staticmethod
    def _positions(metadata: dict[str, Any]) -> list[list[float | int]]:
        raw = metadata.get("positions") or metadata.get("position_int") or []
        if not isinstance(raw, list):
            return []
        if raw and all(isinstance(item, int | float) for item in raw):
            raw = [raw]
        positions: list[list[float | int]] = []
        for item in raw:
            if not isinstance(item, list) or len(item) < 5:
                continue
            try:
                positions.append(
                    [
                        int(item[0]),
                        float(item[1]),
                        float(item[2]),
                        float(item[3]),
                        float(item[4]),
                    ]
                )
            except (TypeError, ValueError):
                continue
        return positions

    @staticmethod
    def _page_range(
        chunk: EvidenceChunkRecord,
        metadata: dict[str, Any],
        positions: list[list[float | int]],
    ) -> list[int]:
        raw = metadata.get("page_range")
        if isinstance(raw, list):
            pages = []
            for item in raw:
                try:
                    pages.append(int(item))
                except (TypeError, ValueError):
                    continue
            if pages:
                return sorted(set(pages))
        pages = {int(pos[0]) for pos in positions if pos}
        if chunk.page_num is not None:
            pages.add(int(chunk.page_num))
        return sorted(pages)

    @staticmethod
    def _structured_payload(chunk: EvidenceChunkRecord) -> dict[str, Any]:
        metadata = chunk.metadata or {}
        table = metadata.get("table")
        if table is None:
            table = metadata.get("normalized_table")
        if table is None:
            table = ChunkInspectorService._table_payload_from_metadata(metadata)
        visual = metadata.get("media.visual_payload")
        if visual is None:
            media = metadata.get("media")
            visual = media.get("visual_payload") if isinstance(media, dict) else None
        equation = metadata.get("equation") or metadata.get("latex")
        payload: dict[str, Any] = {}
        if isinstance(table, dict):
            payload["table"] = table
        elif table:
            payload["table"] = {"raw": table}
        if isinstance(visual, dict):
            payload["visual"] = visual
        elif visual:
            payload["visual"] = {"raw": visual}
        if equation:
            payload["equation"] = equation
        if metadata.get("code_language"):
            payload["code"] = {"language": metadata.get("code_language")}
        return payload

    @staticmethod
    def _markdown_payload(chunk: EvidenceChunkRecord) -> str | None:
        structured = ChunkInspectorService._structured_payload(chunk)
        table = structured.get("table")
        if isinstance(table, dict):
            markdown = table.get("markdown") or table.get("markdown_table")
            if markdown:
                return str(markdown)
            generated = ChunkInspectorService._markdown_from_table_payload(table)
            if generated:
                return generated
        return None

    @staticmethod
    def _table_payload_from_metadata(metadata: dict[str, Any]) -> dict[str, Any] | None:
        columns = ChunkInspectorService._first_table_columns(metadata.get("table_columns"))
        rows = ChunkInspectorService._flatten_table_rows(metadata.get("table_rows"))
        markdowns = ChunkInspectorService._string_values_from_any(
            metadata.get("table_markdowns") or metadata.get("table_markdown")
        )
        captions = ChunkInspectorService._string_values_from_any(
            metadata.get("caption_texts") or metadata.get("table_caption")
        )
        if not columns and not rows and not markdowns:
            return None
        payload: dict[str, Any] = {
            "source": "metadata_table_fields",
            "columns": columns,
            "rows": rows,
        }
        if markdowns:
            payload["markdown"] = markdowns[0]
        if captions:
            payload["caption"] = captions[0]
        table_id = metadata.get("table_id")
        if table_id:
            payload["table_id"] = str(table_id)
        if metadata.get("media_split_part_count") is not None:
            payload["split_part_count"] = metadata.get("media_split_part_count")
        if metadata.get("media_split_part_index") is not None:
            payload["split_part_index"] = metadata.get("media_split_part_index")
        if metadata.get("table_part_count") is not None:
            payload["part_count"] = metadata.get("table_part_count")
        if metadata.get("table_part_index") is not None:
            payload["part_index"] = metadata.get("table_part_index")
        row_range = metadata.get("table_row_range") or metadata.get("row_range")
        if isinstance(row_range, list) and len(row_range) == 2:
            payload["row_range"] = row_range
        if metadata.get("table_full_row_count") is not None:
            payload["full_row_count"] = metadata.get("table_full_row_count")
        if metadata.get("table_full_column_count") is not None:
            payload["full_column_count"] = metadata.get("table_full_column_count")
        return payload

    @staticmethod
    def _first_table_columns(value: Any) -> list[str]:
        for group in ChunkInspectorService._as_list(value):
            columns = [
                " ".join(str(cell or "").split())
                for cell in ChunkInspectorService._as_list(group)
                if " ".join(str(cell or "").split())
            ]
            if columns:
                return columns
        return []

    @staticmethod
    def _flatten_table_rows(value: Any) -> list[list[str]]:
        rows: list[list[str]] = []
        for group in ChunkInspectorService._as_list(value):
            if isinstance(group, dict):
                row = [
                    " ".join(str(item or "").split())
                    for item in group.values()
                    if " ".join(str(item or "").split())
                ]
                if row:
                    rows.append(row)
                continue
            if not isinstance(group, list):
                continue
            if group and all(not isinstance(item, list | tuple | dict) for item in group):
                row = [
                    " ".join(str(item or "").split())
                    for item in group
                    if " ".join(str(item or "").split())
                ]
                if row:
                    rows.append(row)
                continue
            for item in group:
                if isinstance(item, dict):
                    row = [
                        " ".join(str(cell or "").split())
                        for cell in item.values()
                        if " ".join(str(cell or "").split())
                    ]
                else:
                    row = [
                        " ".join(str(cell or "").split())
                        for cell in ChunkInspectorService._as_list(item)
                        if " ".join(str(cell or "").split())
                    ]
                if row:
                    rows.append(row)
        return rows

    @staticmethod
    def _as_list(value: Any) -> list[Any]:
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _string_values_from_any(value: Any) -> list[str]:
        values: list[str] = []
        for item in ChunkInspectorService._as_list(value):
            text = " ".join(str(item or "").split())
            if text:
                values.append(text)
        return values

    @staticmethod
    def _markdown_from_table_payload(table: dict[str, Any]) -> str | None:
        columns = [
            str(cell)
            for cell in ChunkInspectorService._as_list(table.get("columns"))
            if str(cell).strip()
        ]
        rows = [
            [str(cell) for cell in row]
            for row in ChunkInspectorService._flatten_table_rows(table.get("rows"))
        ]
        if not columns or not rows:
            return None

        def row_line(cells: list[str]) -> str:
            padded = cells[: len(columns)] + [""] * max(0, len(columns) - len(cells))
            return "| " + " | ".join(cell.replace("|", "\\|") for cell in padded) + " |"

        return "\n".join(
            [
                row_line(columns),
                "| " + " | ".join("---" for _ in columns) + " |",
                *[row_line(row) for row in rows],
            ]
        )

    @staticmethod
    def _quality_flags(
        chunk: EvidenceChunkRecord,
        *,
        section_path: list[str],
        positions: list[list[float | int]],
        has_table: bool,
        has_visual: bool,
        has_equation: bool,
    ) -> list[str]:
        flags: list[str] = []
        text = (chunk.text or "").strip()
        if not text:
            flags.append("empty_text")
        elif len(text) < 30:
            flags.append("near_empty")
        if chunk.token_count > 1200:
            flags.append("oversized")
        if not chunk.section_title and not section_path:
            flags.append("missing_section")
        if chunk.page_num is None and not positions:
            flags.append("missing_position")
        structured = ChunkInspectorService._structured_payload(chunk)
        table = structured.get("table")
        if has_table and not (
            isinstance(table, dict)
            and (table.get("markdown") or table.get("markdown_table") or table.get("rows"))
        ):
            flags.append("table_without_markdown")
        visual = structured.get("visual")
        if has_visual and not (
            isinstance(visual, dict)
            and (
                visual.get("description")
                or visual.get("summary")
                or visual.get("transcribed_text")
            )
        ):
            flags.append("visual_without_description")
        if has_equation and "$" not in text and "\\(" not in text:
            flags.append("equation_unrenderable")
        return flags

    @staticmethod
    def _neighbors(
        chunk: EvidenceChunkRecord,
        chunks: list[EvidenceChunkRecord],
    ) -> ChunkNeighborsView:
        ids = [candidate.chunk_id for candidate in chunks]
        try:
            index = ids.index(chunk.chunk_id)
        except ValueError:
            index = -1
        metadata = chunk.metadata or {}
        return ChunkNeighborsView(
            previous_chunk_id=ids[index - 1] if index > 0 else None,
            next_chunk_id=ids[index + 1] if 0 <= index < len(ids) - 1 else None,
            parent_chunk_id=(
                str(metadata.get("parent_chunk_id"))
                if metadata.get("parent_chunk_id")
                else None
            ),
            child_chunk_ids=[
                str(item)
                for item in metadata.get("child_chunk_ids", [])
                if item is not None
            ]
            if isinstance(metadata.get("child_chunk_ids"), list)
            else [],
        )

    @staticmethod
    def _summary(
        chunks: list[EvidenceChunkRecord],
        items: list[ChunkListItemView],
    ) -> ChunkQualitySummaryView:
        token_counts = [chunk.token_count for chunk in chunks]
        hash_counts = Counter(chunk.chunk_hash for chunk in chunks)
        flag_counts = Counter(flag for item in items for flag in item.quality_flags)
        total_tokens = sum(token_counts)
        total_chunks = len(chunks)
        return ChunkQualitySummaryView(
            total_chunks=total_chunks,
            total_tokens=total_tokens,
            avg_tokens=round(total_tokens / total_chunks, 2) if total_chunks else 0.0,
            max_tokens=max(token_counts, default=0),
            empty_or_near_empty_chunks=sum(
                1
                for item in items
                if "empty_text" in item.quality_flags
                or "near_empty" in item.quality_flags
            ),
            oversized_chunks=sum(1 for item in items if "oversized" in item.quality_flags),
            chunks_without_section=sum(
                1 for item in items if "missing_section" in item.quality_flags
            ),
            chunks_without_position=sum(
                1 for item in items if "missing_position" in item.quality_flags
            ),
            table_chunks=sum(1 for item in items if item.has_table),
            visual_chunks=sum(1 for item in items if item.has_visual),
            equation_chunks=sum(1 for item in items if item.has_equation),
            duplicate_chunk_hashes=sum(
                count - 1 for count in hash_counts.values() if count > 1
            ),
            quality_flag_counts=dict(sorted(flag_counts.items())),
        )
