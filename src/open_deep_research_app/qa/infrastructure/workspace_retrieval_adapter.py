"""Workspace-aware retrieval adapter for Phase 3 retrieval tests."""

from __future__ import annotations

import os
import time
import uuid

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.retrieval.chunk_retriever import HybridChunkRetriever
from open_deep_research_app.qa.domain.models import (
    RetrievalItem,
    RetrievalScore,
    RetrievalTrace,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


class WorkspaceRetrievalAdapter:
    def __init__(
        self,
        *,
        storage: LocalStorageAdapter,
        path_resolver: WorkspacePathResolver,
        source_repo: WorkspaceSourceRepository,
    ) -> None:
        self.storage = storage
        self.path_resolver = path_resolver
        self.source_repo = source_repo

    def _build_store(self, workspace_context: WorkspaceContext) -> EvidenceStore:
        evidence_path = self.storage.resolve_path(workspace_context.evidence_store_key)
        return EvidenceStore(str(evidence_path))

    @staticmethod
    def _is_citation_safe(*, document, source_type: str | None) -> bool:
        raw_source_type = getattr(source_type, "value", source_type)
        normalized_source_type = str(raw_source_type or "").strip().lower()
        metadata_value = document.metadata.get("citation_safe")
        if document.citation_safe:
            return True
        # Workspace-owned text/pdf/file assets are product-local sources and are
        # allowed to be cited even when core ingestion marks short content as
        # low-content/unsafe.
        if normalized_source_type in {"text", "pdf", "file"}:
            return True
        if isinstance(metadata_value, bool):
            return metadata_value
        if isinstance(metadata_value, str):
            return metadata_value.strip().lower() in {"1", "true", "yes", "y"}
        return False

    def retrieve(
        self,
        *,
        workspace_context: WorkspaceContext,
        query: str,
        source_scope,
        settings,
        profile_override: str | None = None,
        top_k: int | None = None,
        rerank_override: bool | None = None,
    ) -> dict:
        start = time.perf_counter()
        store = self._build_store(workspace_context)
        evidence_path = self.storage.resolve_path(workspace_context.evidence_store_key)

        active_sources = {
            source["workspace_source_id"]: source
            for source in self.source_repo.list_for_workspace(workspace_context.workspace_id)
            if source["business_status"] == "active"
            and source["ingestion_status"] == "ready"
            and source.get("document_id")
        }
        active_document_ids = {
            str(source["document_id"])
            for source in active_sources.values()
            if source.get("document_id")
        }
        scoped_sources = set(source_scope.workspace_source_ids)
        if not scoped_sources:
            scoped_sources = set(active_sources)
        scoped_document_ids = {
            str(source["document_id"])
            for source_id, source in active_sources.items()
            if source_id in scoped_sources and source.get("document_id")
        }

        retrieval_limit = max(top_k or settings.fusion_top_k, 20)
        fts_raw_matches = store.search_chunks_fts(query, limit=max(retrieval_limit * 4, 40))
        configurable = Configuration(
            evidence_store_path=str(evidence_path),
            retrieval_ranking_profile=profile_override or settings.retrieval_profile or "fts_only",
            enable_hybrid_retrieval=True,
            enable_llm_reranker=bool(rerank_override if rerank_override is not None else settings.rerank_enabled),
            llm_reranker_top_n=settings.rerank_top_k,
            embedding_api_key=os.environ.get("DASHSCOPE_API_KEY"),
            disable_embedding_when_mock=False,
        )
        retriever = HybridChunkRetriever(store=store, configurable=configurable)
        raw_results = retriever.retrieve(
            query=query,
            run_id=f"retrieval_test:{uuid.uuid4().hex[:8]}",
            task_id="retrieval_test",
            limit=max(retrieval_limit * 4, 40),
            write_scores=False,
            ranking_profile=profile_override or settings.retrieval_profile or "fts_only",
            purpose="user_query",
        )
        post_filter_used = False
        if not raw_results and fts_raw_matches:
            post_filter_used = True
            raw_results = [
                {
                    "chunk": match["chunk"],
                    "document": match["document"],
                    "bm25_score": float(match["bm25_score"]),
                    "embedding_score": 0.0,
                    "final_score": float(-match["bm25_score"]),
                    "matched_by": ["fts_fallback"],
                }
                for match in fts_raw_matches
            ]

        filtered_inactive_sources = 0
        filtered_inactive_documents = 0
        filtered_unsafe_chunks = 0
        safe_selected: list[RetrievalItem] = []
        unsafe_selected: list[RetrievalItem] = []
        seen_chunk_ids: set[str] = set()
        for match in raw_results:
            if isinstance(match, dict):
                chunk = match["chunk"]
                document = match["document"]
                bm25_score = float(match.get("bm25_score") or 0.0)
                dense_score = float(match.get("embedding_score") or 0.0)
                final_score = float(match.get("final_score") or 0.0)
                matched_by = list(match.get("matched_by") or [])
            else:
                chunk = match.chunk
                document = match.document
                bm25_score = float(match.bm25_score)
                dense_score = float(match.embedding_score)
                final_score = float(match.final_score)
                matched_by = list(match.matched_by)
            source_id = str(
                chunk.metadata.get("workspace_source_id")
                or document.metadata.get("workspace_source_id")
                or ""
            )
            if source_id not in active_sources or source_id not in scoped_sources:
                filtered_inactive_sources += 1
                continue
            source = active_sources[source_id]
            if document.document_id not in active_document_ids or document.document_id not in scoped_document_ids:
                filtered_inactive_documents += 1
                continue
            if chunk.chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk.chunk_id)
            item = RetrievalItem(
                chunk_id=chunk.chunk_id,
                document_id=document.document_id,
                workspace_source_id=source_id,
                source_title=document.title,
                source_type=source["source_type"],
                source_url=document.canonical_url or document.original_url,
                storage_key=None,
                page_num=chunk.page_num,
                section_title=chunk.section_title,
                text=chunk.text,
                score=RetrievalScore(
                    bm25=bm25_score,
                    dense=dense_score,
                    final=final_score,
                ),
                retrieval_channels=matched_by,
                parent_chunk_id=chunk.metadata.get("parent_chunk_id"),
                chunk_level=chunk.metadata.get("chunk_level"),
                retrieval_role=chunk.metadata.get("retrieval_role"),
                citation_safe=self._is_citation_safe(
                    document=document,
                    source_type=source["source_type"],
                ),
            )
            if item.citation_safe:
                safe_selected.append(item)
            else:
                filtered_unsafe_chunks += 1
                unsafe_selected.append(item)
            if len(safe_selected) >= retrieval_limit and len(unsafe_selected) >= retrieval_limit:
                break

        warnings: list[str] = []
        if safe_selected:
            selected = safe_selected[:retrieval_limit]
        else:
            selected = unsafe_selected[:retrieval_limit]
            if selected:
                warnings.append("NO_CITATION_SAFE_RESULTS")
        if post_filter_used:
            warnings.append("POST_FILTER_USED")

        latency_ms = int((time.perf_counter() - start) * 1000)
        trace = RetrievalTrace(
            query=query,
            profile=profile_override or settings.retrieval_profile or "fts_only",
            bm25_hits=len(raw_results),
            dense_hits=0,
            fusion_candidates=len(raw_results),
            rerank_enabled=bool(
                rerank_override if rerank_override is not None else settings.rerank_enabled
            ),
            rerank_candidates=min(len(raw_results), settings.rerank_top_k),
            selected_count=len(selected),
            fallback_level=0,
            filtered_inactive_sources=filtered_inactive_sources,
            filtered_inactive_documents=filtered_inactive_documents,
            filtered_unsafe_chunks=filtered_unsafe_chunks,
            latency_ms=latency_ms,
            warnings=warnings,
        )
        return {
            "profile": trace.profile,
            "results": selected,
            "trace": trace,
        }
