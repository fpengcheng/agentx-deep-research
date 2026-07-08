"""Build LLM-facing retrieval context from raw retrieval results."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from open_deep_research.retrieval.retrieval_context import (
    DocAggregation,
    RetrievalContext,
    RetrievedChunk,
    ScoreDetail,
)
from open_deep_research.retrieval.structured_evidence import render_structured_evidence


class PromptContextFormatter:
    """Render retrieved chunks into a compact tree-style prompt context."""

    CHUNK_TEMPLATE = (
        "ID: {chunk_id}\n"
        "├── Title: {document_name}\n"
        "{source_line}"
        "{page_line}"
        "{section_line}"
        "└── Content:\n"
        "    {content}\n\n"
    )

    def format(self, chunks: list[RetrievedChunk], max_tokens: int = 4000) -> str:
        if not chunks:
            return ""
        parts: list[str] = []
        total_tokens = 0
        limit = int(max_tokens * 0.97)
        for chunk in chunks:
            source_line = f"├── URL: {chunk.source_url}\n" if chunk.source_url else ""
            page_line = f"├── Page: {chunk.page_num}\n" if chunk.page_num else ""
            section_line = (
                f"├── Section: {' > '.join(chunk.section_path)}\n"
                if chunk.section_path
                else ""
            )
            block = self.CHUNK_TEMPLATE.format(
                chunk_id=chunk.chunk_id,
                document_name=chunk.document_name or "Unknown",
                source_line=source_line,
                page_line=page_line,
                section_line=section_line,
                content=self._content_with_structured_evidence(chunk),
            )
            estimated_tokens = self._estimate_tokens(block)
            if total_tokens + estimated_tokens > limit:
                break
            parts.append(block)
            total_tokens += estimated_tokens
        return "".join(parts)

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        english_words = len(re.findall(r"[A-Za-z]+", text))
        other_chars = max(len(text) - chinese_chars - english_words, 0)
        return int(chinese_chars * 1.5 + english_words * 1.3 + other_chars * 0.3)

    @staticmethod
    def _content_with_structured_evidence(chunk: RetrievedChunk) -> str:
        structured = render_structured_evidence(chunk.metadata)
        if not structured:
            return chunk.content
        return "\n".join([chunk.content.rstrip(), "", structured]).strip()


class RetrievalContextBuilder:
    """Normalize retrieval outputs into a prompt and a structured trace contract."""

    def __init__(
        self,
        *,
        max_tokens: int = 4000,
        include_scores_in_context: bool = False,
    ) -> None:
        self.max_tokens = max_tokens
        self.include_scores_in_context = include_scores_in_context
        self.formatter = PromptContextFormatter()

    def build(
        self,
        query: str,
        raw_results: Iterable[Any],
        retrieval_params: dict | None = None,
    ) -> RetrievalContext:
        raw_list = list(raw_results or [])
        if not raw_list:
            return RetrievalContext(
                query=query,
                prompt_context="",
                retrieval_params=retrieval_params or {},
            )

        chunks = self._normalize(raw_list)
        prompt_context = self.formatter.format(chunks, self.max_tokens)
        if self.include_scores_in_context and prompt_context:
            prompt_context = self._append_score_lines(prompt_context, chunks)
        return RetrievalContext(
            query=query,
            prompt_context=prompt_context,
            references=chunks,
            doc_aggs=self._build_doc_aggs(chunks),
            scores=[self._build_score(chunk) for chunk in chunks],
            retrieval_params=retrieval_params or {},
            total_candidates=len(raw_list),
            filtered_count=len(chunks),
        )

    def _normalize(self, results: list[Any]) -> list[RetrievedChunk]:
        chunks: list[RetrievedChunk] = []
        for item in results:
            payload = self._coerce_item_to_payload(item)
            chunk_id = str(payload.get("chunk_id") or payload.get("id") or "").strip()
            content = str(payload.get("content") or payload.get("content_with_weight") or "").strip()
            document_id = str(payload.get("doc_id") or payload.get("document_id") or "").strip()
            if not chunk_id or not content:
                continue
            page_num = payload.get("page_num")
            if page_num is None and isinstance(payload.get("page_num_int"), list):
                page_candidates = payload.get("page_num_int") or []
                page_num = page_candidates[0] if page_candidates else None
            positions = payload.get("positions") or payload.get("position_int")
            section_path = payload.get("section_path") or []
            metadata = dict(payload.get("metadata") or {})
            if not isinstance(section_path, list):
                section_path = list(section_path) if section_path else []
            chunks.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    content=content,
                    document_id=document_id,
                    document_name=str(
                        payload.get("docnm_kwd")
                        or payload.get("document_name")
                        or payload.get("title")
                        or document_id
                    ),
                    chunk_type=str(payload.get("doc_type_kwd") or payload.get("chunk_type") or "text"),
                    similarity=float(payload.get("similarity") or payload.get("final_score") or 0.0),
                    vector_similarity=self._maybe_float(
                        payload.get("vector_similarity")
                        or payload.get("embedding_score")
                    ),
                    term_similarity=self._maybe_float(
                        payload.get("term_similarity")
                        or payload.get("bm25_score")
                    ),
                    page_num=int(page_num) if isinstance(page_num, int | float) and page_num is not None else None,
                    positions=list(positions) if isinstance(positions, list) else None,
                    section_path=list(section_path),
                    source_url=payload.get("url") or payload.get("source_url"),
                    image_ref=payload.get("image_id") or payload.get("img_id"),
                    mom_id=payload.get("mom_id") or payload.get("parent_chunk_id"),
                    mom_content=payload.get("mom_content") or payload.get("mom"),
                    metadata=metadata,
                )
            )
        return chunks

    @staticmethod
    def _coerce_item_to_payload(item: Any) -> dict[str, Any]:
        if isinstance(item, dict):
            payload = dict(item)
            metadata = (
                dict(payload.get("metadata") or {})
                if isinstance(payload.get("metadata"), dict)
                else {}
            )
            if "chunk_text" in payload:
                evidence_id = payload.get("id") or payload.get("evidence_id") or "unknown"
                return {
                    "chunk_id": metadata.get("chunk_id") or f"E{evidence_id}",
                    "content": payload.get("chunk_text") or payload.get("summary") or "",
                    "document_id": metadata.get("document_id") or "",
                    "document_name": payload.get("title") or metadata.get("document_name") or "",
                    "chunk_type": metadata.get("chunk_type", "text"),
                    "similarity": payload.get("relevance_score") or payload.get("score") or 0.0,
                    "vector_similarity": metadata.get("vector_similarity"),
                    "term_similarity": metadata.get("term_similarity"),
                    "page_num": metadata.get("page") or metadata.get("page_num"),
                    "positions": metadata.get("positions"),
                    "section_path": metadata.get("section_path") or [],
                    "source_url": payload.get("source_url") or metadata.get("source_url"),
                    "mom_id": metadata.get("parent_chunk_id"),
                    "metadata": metadata,
                }
            return payload
        chunk = getattr(item, "chunk", None)
        document = getattr(item, "document", None)
        if chunk is not None:
            metadata = dict(getattr(chunk, "metadata", {}) or {})
            return {
                "chunk_id": getattr(chunk, "chunk_id", ""),
                "content": getattr(chunk, "text", ""),
                "document_id": getattr(chunk, "document_id", ""),
                "document_name": getattr(document, "title", None) or getattr(chunk, "section_title", None) or getattr(chunk, "document_id", ""),
                "chunk_type": metadata.get("chunk_type", "text"),
                "similarity": getattr(item, "final_score", 0.0),
                "vector_similarity": getattr(item, "embedding_score", None),
                "term_similarity": getattr(item, "bm25_score", None),
                "page_num": getattr(chunk, "page_num", None),
                "positions": metadata.get("positions"),
                "section_path": metadata.get("section_path") or [],
                "source_url": (
                    getattr(document, "canonical_url", None)
                    or getattr(document, "original_url", None)
                ),
                "mom_id": metadata.get("parent_chunk_id"),
                "metadata": metadata,
            }
        return {}

    @staticmethod
    def _build_doc_aggs(chunks: list[RetrievedChunk]) -> list[DocAggregation]:
        aggs: dict[str, DocAggregation] = {}
        for chunk in chunks:
            key = chunk.document_id or chunk.document_name
            if key not in aggs:
                aggs[key] = DocAggregation(
                    document_name=chunk.document_name,
                    document_id=chunk.document_id,
                    chunk_count=0,
                    total_score=0.0,
                )
            aggs[key].chunk_count += 1
            aggs[key].total_score += chunk.similarity
        return sorted(aggs.values(), key=lambda item: item.total_score, reverse=True)

    @staticmethod
    def _build_score(chunk: RetrievedChunk) -> ScoreDetail:
        return ScoreDetail(
            chunk_id=chunk.chunk_id,
            total_score=chunk.similarity,
            vector_score=chunk.vector_similarity,
            term_score=chunk.term_similarity,
        )

    def _append_score_lines(self, prompt_context: str, chunks: list[RetrievedChunk]) -> str:
        score_lines = [
            f"- {chunk.chunk_id}: total={chunk.similarity:.4f}"
            + (
                f", vector={chunk.vector_similarity:.4f}"
                if chunk.vector_similarity is not None
                else ""
            )
            + (
                f", term={chunk.term_similarity:.4f}"
                if chunk.term_similarity is not None
                else ""
            )
            for chunk in chunks
        ]
        return "\n".join([prompt_context.rstrip(), "Score Details:", *score_lines]).strip()

    @staticmethod
    def _maybe_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
