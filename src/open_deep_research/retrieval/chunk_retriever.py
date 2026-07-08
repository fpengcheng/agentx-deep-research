"""Chunk-level retrieval over full-text evidence tables."""

from __future__ import annotations

import asyncio
import os
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from openai import AsyncOpenAI

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    ChunkEmbeddingRecord,
    ChunkScoreRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    RetrievalEventRecord,
    cosine_similarity,
    is_chunk_writer_eligible,
)
from open_deep_research.evidence.embeddings import (
    MockEmbeddingProvider,
    create_embedding_provider,
    create_fallback_embedding_provider,
    embed_with_fallback,
)
from open_deep_research.retrieval.retrieval_evaluator import EvidenceEvaluator
from open_deep_research.retrieval.source_policy import (
    SourceRequirement,
    allowed_source_families,
    document_citation_safe,
    document_source_filter_reasons,
    document_source_quality_score,
    source_requirement_score,
)
from open_deep_research.retrieval.structured_evidence import has_structured_evidence
from open_deep_research.retrieval.tokenizer import AgentXRetrievalTokenizer
from open_deep_research.retrieval_text_fields import (
    embedding_text_for_chunk,
    embedding_text_hash_for_chunk,
    retrieval_text_from_chunk,
)


@dataclass
class ChunkRetrievalMatch:
    """One scored chunk retrieval result."""

    chunk: EvidenceChunkRecord
    document: DocumentRecord
    bm25_score: float
    bm25_raw: float
    embedding_score: float
    bm25_rrf_score: float
    embedding_rrf_score: float
    title_entity_score: float
    final_score: float
    relevance_score: float
    support_potential_score: float
    source_quality_score: float
    source_constraint_score: float
    freshness_score: float
    rank: int
    rationale: str
    matched_by: list[str]
    title_entity_gate_pass: bool = False
    title_entity_adjacent_promotion: bool = False
    title_entity_gate_reasons: list[str] = field(default_factory=list)
    bm25_gap_ratio_to_previous: float | None = None
    query_strong_entity: bool = False
    toc_matched: bool = False
    toc_match_titles: list[str] = field(default_factory=list)
    expanded_from_child_count: int = 0
    expanded_from_child_ids: list[str] = field(default_factory=list)
    intent_boost_score: float = 0.0
    token_feature_score: float = 0.0
    token_feature_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class EmbeddingScoreTrace:
    """Embedding score payload plus provider trace for persisted retrieval scores."""

    scores_by_index: dict[int, float]
    scores_by_chunk_id: dict[str, float]
    provider: str | None
    model: str | None
    dimension: int | None
    is_mock: bool | None
    mode: str
    fallback_used: bool
    error: str | None = None
    cache_hit_count: int = 0
    cache_miss_count: int = 0


@dataclass(frozen=True)
class CandidateFilterTrace:
    """Rejected candidate trace used to explain retrieval filtering decisions."""

    rejected_count: int
    reasons: dict[str, int]
    examples: list[dict[str, Any]]


@dataclass(frozen=True)
class LLMRerankTrace:
    """Trace payload for optional LLM reranking over selected candidates."""

    applied: bool
    model: str | None = None
    top_n: int = 0
    excerpt_chars: int = 0
    raw_response: str | None = None
    latency_seconds: float = 0.0
    error: str | None = None


class RetrievalRankingProfile(StrEnum):
    """Ranking profiles for chunk-level retrieval ablations."""

    FTS_ONLY = "fts_only"
    DENSE_ONLY = "dense_only"
    HYBRID_CURRENT = "hybrid_current"
    BM25_EMBEDDING = "bm25_embedding"
    BM25_SUPPORT_POTENTIAL = "bm25_support_potential"
    BM25_SOURCE_QUALITY = "bm25_source_quality"
    BEIR_BM25_STRONG = "beir_bm25_strong"
    BEIR_TITLE_ENTITY_BOOST = "beir_title_entity_boost"
    BEIR_GATED_TITLE_ENTITY_BOOST = "beir_gated_title_entity_boost"
    HYBRID_RRF_EQUAL = "hybrid_rrf_equal"
    HYBRID_RRF_BM25_BOOST = "hybrid_rrf_bm25_boost"
    HYBRID_RRF_DENSE_BOOST = "hybrid_rrf_dense_boost"
    HYBRID_RRF_DENSE_80 = "hybrid_rrf_dense_80"
    HYBRID_CALIBRATED_DENSE_50 = "hybrid_calibrated_dense_50"
    HYBRID_CALIBRATED_DENSE_60 = "hybrid_calibrated_dense_60"
    HYBRID_CALIBRATED_DENSE_70 = "hybrid_calibrated_dense_70"
    HYBRID_CALIBRATED_DENSE_80 = "hybrid_calibrated_dense_80"
    HYBRID_STATIC_ACADEMIC = "hybrid_static_academic"
    HYBRID_WEB_RESEARCH = "hybrid_web_research"
    HYBRID_OFFICIAL_SOURCE = "hybrid_official_source"
    HYBRID_WITH_RERANKER = "hybrid_with_reranker"


def normalize_rank_based(raw_scores: list[float]) -> list[float]:
    """Normalize sparse/BM25-style scores by rank, preserving input order."""

    if not raw_scores:
        return []
    indexed = sorted(
        enumerate(raw_scores),
        key=lambda item: item[1],
        reverse=True,
    )
    total = len(raw_scores)
    normalized = [0.0] * total
    for rank, (index, _score) in enumerate(indexed):
        normalized[index] = 1.0 - (rank / max(total, 1))
    return normalized


def normalize_minmax(raw_scores: list[float]) -> list[float]:
    """Min-max normalize dense or heuristic score components."""

    if not raw_scores:
        return []
    minimum = min(raw_scores)
    maximum = max(raw_scores)
    if maximum == minimum:
        return [1.0 if maximum > 0 else 0.0 for _score in raw_scores]
    return [(score - minimum) / (maximum - minimum) for score in raw_scores]


def reciprocal_rank_fusion_scores(
    scores: list[float],
    *,
    rrf_k: int = 60,
) -> list[float]:
    """Convert comparable candidate scores into RRF scores."""

    if not scores:
        return []
    ranked = sorted(
        enumerate(scores),
        key=lambda item: item[1],
        reverse=True,
    )
    fused = [0.0] * len(scores)
    for rank, (index, _score) in enumerate(ranked, start=1):
        fused[index] = 1.0 / (rrf_k + rank)
    return fused


TITLE_ENTITY_STOPWORDS = {
    "and",
    "are",
    "for",
    "from",
    "have",
    "into",
    "that",
    "the",
    "this",
    "with",
    "without",
}


class RetrievalInputError(RuntimeError):
    """Base exception for invalid retrieval inputs."""


class EmbeddingInputTooLongError(RetrievalInputError):
    def __init__(self, length: int, max_length: int, purpose: str | None = None):
        self.length = length
        self.max_length = max_length
        self.purpose = purpose
        super().__init__(
            f"Embedding input too long: length={length}, max_length={max_length}, purpose={purpose}"
        )


class EmbeddingProviderInvalidInputError(RetrievalInputError):
    """Raised when the embedding provider rejects the request payload."""


class EmbeddingProviderTimeoutError(RetrievalInputError):
    """Raised when the embedding provider exceeds a local hard timeout."""


class MockEmbeddingDisabledError(RetrievalInputError):
    """Raised when mock fallback would be required but is explicitly disabled."""


def title_entity_overlap_score(query: str, title: str | None) -> float:
    """Score overlap between query terms and source title/section terms."""

    query_tokens = _entity_tokens(query)
    title_tokens = _entity_tokens(title or "")
    if not query_tokens or not title_tokens:
        return 0.0
    overlap = query_tokens & title_tokens
    if not overlap:
        return 0.0
    return min(
        1.0,
        (len(overlap) / max(1, len(query_tokens))) * 0.70
        + (len(overlap) / max(1, len(title_tokens))) * 0.30,
    )


def _entity_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for raw_token in re.findall(r"[A-Za-z0-9][A-Za-z0-9+\-]{1,}", text):
        token = raw_token.lower()
        if token in TITLE_ENTITY_STOPWORDS:
            continue
        if (
            len(token) >= 4
            or any(char.isdigit() for char in token)
            or raw_token.isupper()
            or any(char.isupper() for char in raw_token[1:])
        ):
            tokens.add(token)
    return tokens


def profile_uses_dense_candidates(profile: RetrievalRankingProfile) -> bool:
    """Whether a profile should pay the dense candidate-generation cost."""

    return profile not in {
        RetrievalRankingProfile.FTS_ONLY,
        RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST,
        RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST,
    }


def query_has_strong_entity(query: str) -> bool:
    """Detect whether the query carries a strong entity/title-like lexical signal."""

    tokens = _entity_tokens(query)
    if not tokens:
        return False
    if any(any(char.isdigit() for char in token) for token in tokens):
        return True
    return len(tokens) >= 2


def bm25_gap_ratio_to_previous(
    current_bm25_raw: float,
    previous_bm25_raw: float | None,
) -> float | None:
    """Compute a conservative near-tie proxy from adjacent FTS raw scores."""

    if previous_bm25_raw is None:
        return None
    previous_signal = -float(previous_bm25_raw)
    current_signal = -float(current_bm25_raw)
    if previous_signal <= 0:
        return None
    return max(0.0, previous_signal - current_signal) / previous_signal


class HybridChunkRetriever:
    """Retrieve and score document-backed chunks for a task query."""

    def __init__(
        self,
        *,
        store: EvidenceStore,
        configurable: Configuration,
    ) -> None:
        self.store = store
        self.configurable = configurable

    def retrieve(
        self,
        *,
        query: str,
        run_id: str,
        task_id: str,
        event_id: str | None = None,
        limit: int = 20,
        source_families: list[str] | None = None,
        source_requirement: SourceRequirement | None = None,
        write_scores: bool = True,
        ranking_profile: str | None = None,
        purpose: str | None = None,
    ) -> list[ChunkRetrievalMatch]:
        """Return top chunks and optionally persist task-scoped chunk scores."""

        effective_source_families = source_families or allowed_source_families(source_requirement)
        profile = self._ranking_profile(ranking_profile)
        candidate_limit = max(limit, limit * 4)
        fts_raw_matches = self.store.search_chunks_fts(
            query,
            limit=candidate_limit,
            source_families=effective_source_families,
        )
        fts_matches, fts_rejections = self._eligible_matches(
            fts_raw_matches,
            source_families=effective_source_families,
            source_requirement=source_requirement,
            matched_by="fts",
        )
        dense_pool: list[dict[str, Any]] = []
        dense_matches: list[dict[str, Any]] = []
        dense_rejections = CandidateFilterTrace(0, {}, [])
        if not profile_uses_dense_candidates(profile):
            embedding_trace = self._skipped_embedding_trace(
                "skipped_fts_only"
                if profile == RetrievalRankingProfile.FTS_ONLY
                else "skipped_title_entity_boost"
            )
            raw_matches = self._merge_candidate_matches(fts_matches)
        else:
            self._validate_embedding_input(query, purpose)
            dense_pool, dense_rejections = self._dense_pool_matches(
                source_families=effective_source_families,
                source_requirement=source_requirement,
            )
            if not fts_matches and not dense_pool:
                embedding_trace = self._skipped_embedding_trace("no_candidates")
                self._write_retrieval_trace_event(
                    event_id=event_id,
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    source_families=effective_source_families,
                    source_requirement=source_requirement,
                    profile=profile,
                    candidate_limit=candidate_limit,
                    fts_raw_count=len(fts_raw_matches),
                    fts_eligible_count=0,
                    fts_rejections=fts_rejections,
                    dense_pool_count=0,
                    dense_selected_count=0,
                    dense_rejections=dense_rejections,
                    merged_matches=[],
                    selected=[],
                    embedding_trace=embedding_trace,
                    llm_rerank_trace=LLMRerankTrace(applied=False),
                    toc_trace={"applied": False},
                    section_context_trace={"applied": False},
                    parent_expansion_trace={"applied": False},
                    failure_reason="no_eligible_candidates",
                )
                return []

            embedding_trace = self._embedding_scores(
                query=query,
                chunks=[match["chunk"] for match in dense_pool],
            )
            dense_matches = self._select_dense_matches(
                dense_pool,
                embedding_trace=embedding_trace,
                limit=candidate_limit,
            )
            raw_matches = self._merge_candidate_matches(fts_matches, dense_matches)
        if not raw_matches:
            self._write_retrieval_trace_event(
                event_id=event_id,
                run_id=run_id,
                task_id=task_id,
                query=query,
                source_families=effective_source_families,
                source_requirement=source_requirement,
                profile=profile,
                candidate_limit=candidate_limit,
                fts_raw_count=len(fts_raw_matches),
                fts_eligible_count=len(fts_matches),
                fts_rejections=fts_rejections,
                dense_pool_count=len(dense_pool),
                dense_selected_count=len(dense_matches),
                dense_rejections=dense_rejections,
                merged_matches=[],
                selected=[],
                embedding_trace=embedding_trace,
                llm_rerank_trace=LLMRerankTrace(applied=False),
                toc_trace={"applied": False},
                section_context_trace={"applied": False},
                parent_expansion_trace={"applied": False},
                failure_reason="no_merged_candidates",
            )
            return []
        raw_matches, toc_trace = self._toc_enhance(
            query=query,
            matches=raw_matches,
            source_families=effective_source_families,
            source_requirement=source_requirement,
            limit=candidate_limit,
        )
        raw_matches, section_context_trace = self._section_context_enhance(
            matches=raw_matches,
            source_families=effective_source_families,
            source_requirement=source_requirement,
            limit=candidate_limit,
        )
        evaluations = {
            result.chunk_id: result
            for result in EvidenceEvaluator().evaluate_chunks(
                task_brief=query,
                chunks=[match["chunk"] for match in raw_matches],
                documents_by_id={
                    match["document"].document_id: match["document"]
                    for match in raw_matches
                },
            )
        }
        bm25_components = normalize_rank_based(
            [float(-match["bm25_score"]) for match in raw_matches]
        )
        embedding_raw = [
            embedding_trace.scores_by_chunk_id.get(match["chunk"].chunk_id, 0.0)
            for match in raw_matches
        ]
        embedding_components = normalize_minmax(embedding_raw)
        bm25_rrf_components = reciprocal_rank_fusion_scores(bm25_components)
        embedding_rrf_components = reciprocal_rank_fusion_scores(embedding_components)
        scored: list[ChunkRetrievalMatch] = []
        query_strong_entity = query_has_strong_entity(query)
        for index, match in enumerate(raw_matches):
            bm25_component = bm25_components[index]
            embedding_score = embedding_components[index]
            evaluation = evaluations[match["chunk"].chunk_id]
            title_entity_score = title_entity_overlap_score(
                query,
                " ".join(
                    part
                    for part in [
                        match["document"].title,
                        match["chunk"].section_title,
                    ]
                    if part
                ),
            )
            requirement_score = source_requirement_score(
                match["document"],
                source_requirement,
            )
            source_constraint_score = min(
                evaluation.source_constraint_score,
                requirement_score,
            )
            if (
                profile == RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE
                and source_constraint_score < 0.5
            ):
                continue
            previous_bm25_raw = (
                float(raw_matches[index - 1]["bm25_score"])
                if index > 0
                else None
            )
            gap_ratio = bm25_gap_ratio_to_previous(
                float(match["bm25_score"]),
                previous_bm25_raw,
            )
            title_entity_gate_pass = False
            title_entity_gate_reasons: list[str] = []
            if profile == RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST:
                if query_strong_entity:
                    title_entity_gate_reasons.append("strong_entity")
                if title_entity_score >= 0.35:
                    title_entity_gate_reasons.append("high_title_overlap")
                if gap_ratio is not None and gap_ratio <= 0.05:
                    title_entity_gate_reasons.append("bm25_near_tie")
                title_entity_gate_pass = len(title_entity_gate_reasons) == 3
            relevance_score = max(bm25_component, embedding_score, evaluation.relevance_score)
            final_score, rationale = self._final_score(
                profile=profile,
                bm25_score=bm25_component,
                embedding_score=embedding_score,
                bm25_rrf_score=bm25_rrf_components[index],
                embedding_rrf_score=embedding_rrf_components[index],
                title_entity_score=title_entity_score,
                support_potential_score=evaluation.support_potential_score,
                source_quality_score=evaluation.source_quality_score,
                source_constraint_score=source_constraint_score,
                freshness_score=evaluation.freshness_score,
                embedding_is_mock=bool(embedding_trace.is_mock),
                evaluation_rationale=evaluation.rationale,
                title_entity_gate_pass=title_entity_gate_pass,
            )
            intent_boost_score, intent_boost_reasons = self._table_visual_intent_boost(
                query=query,
                chunk_metadata=match["chunk"].metadata,
            )
            if intent_boost_score:
                final_score += intent_boost_score
                rationale = (
                    f"{rationale} Table/visual intent boost +{intent_boost_score:.3f} "
                    f"({', '.join(intent_boost_reasons)})."
                )
            token_feature_score, token_feature_reasons = self._token_feature_boost(
                query=query,
                chunk=match["chunk"],
            )
            if token_feature_score:
                final_score += token_feature_score
                rationale = (
                    f"{rationale} Token feature boost +{token_feature_score:.3f} "
                    f"({', '.join(token_feature_reasons)})."
                )
            scored.append(
                ChunkRetrievalMatch(
                    chunk=match["chunk"],
                    document=match["document"],
                    bm25_score=bm25_component,
                    bm25_raw=float(match["bm25_score"]),
                    embedding_score=embedding_score,
                    bm25_rrf_score=bm25_rrf_components[index],
                    embedding_rrf_score=embedding_rrf_components[index],
                    title_entity_score=title_entity_score,
                    relevance_score=relevance_score,
                    support_potential_score=evaluation.support_potential_score,
                    source_quality_score=evaluation.source_quality_score,
                    source_constraint_score=source_constraint_score,
                    freshness_score=evaluation.freshness_score,
                    final_score=final_score,
                    title_entity_gate_pass=title_entity_gate_pass,
                    title_entity_gate_reasons=title_entity_gate_reasons,
                    bm25_gap_ratio_to_previous=gap_ratio,
                    query_strong_entity=query_strong_entity,
                    rank=0,
                    rationale=rationale,
                    matched_by=list(match.get("matched_by") or []),
                    toc_matched=bool(match.get("toc_matched")),
                    toc_match_titles=list(match.get("toc_match_titles") or []),
                    intent_boost_score=intent_boost_score,
                    token_feature_score=token_feature_score,
                    token_feature_reasons=token_feature_reasons,
                )
            )

        if profile == RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST:
            scored = self._apply_gated_title_entity_promotions(scored)
        scored, parent_expansion_trace = self._expand_to_parents(scored)
        scored.sort(key=lambda item: item.final_score, reverse=True)
        selected = scored[:limit]
        llm_rerank_trace = LLMRerankTrace(applied=False)
        if (
            profile != RetrievalRankingProfile.FTS_ONLY
            and (
                profile == RetrievalRankingProfile.HYBRID_WITH_RERANKER
                or self.configurable.enable_llm_reranker
            )
        ):
            selected, llm_rerank_trace = self._apply_llm_reranker(
                query=query,
                selected=selected,
            )
        for rank, item in enumerate(selected, start=1):
            item.rank = rank
        if write_scores:
            self.store.write_chunk_scores(
                [
                    ChunkScoreRecord(
                        score_id=f"CS_{uuid.uuid4().hex[:16]}",
                        run_id=run_id,
                        chunk_id=item.chunk.chunk_id,
                        event_id=event_id,
                        task_id=task_id,
                        bm25_score=item.bm25_score,
                        bm25_raw=item.bm25_raw,
                        bm25_norm=item.bm25_score,
                        embedding_score=item.embedding_score,
                        embedding_provider=embedding_trace.provider,
                        embedding_is_mock=embedding_trace.is_mock,
                        relevance_score=item.relevance_score,
                        source_quality_score=item.source_quality_score,
                        freshness_score=item.freshness_score,
                        support_potential_score=item.support_potential_score,
                        source_constraint_score=item.source_constraint_score,
                        final_score=item.final_score,
                        final_rank=item.rank,
                        selected_stage="chunk_retrieval",
                        rationale=item.rationale,
                        ranking_profile=profile.value,
                        score_components={
                            "bm25_norm": item.bm25_score,
                            "embedding_norm": item.embedding_score,
                            "bm25_rrf": item.bm25_rrf_score,
                            "embedding_rrf": item.embedding_rrf_score,
                            "title_entity": item.title_entity_score,
                            "table_visual_intent_boost": item.intent_boost_score,
                            "token_feature_score": item.token_feature_score,
                            "token_feature_reasons": item.token_feature_reasons,
                            "title_entity_gate_pass": item.title_entity_gate_pass,
                            "title_entity_adjacent_promotion": item.title_entity_adjacent_promotion,
                            "title_entity_gate_reasons": item.title_entity_gate_reasons,
                            "bm25_gap_ratio_to_previous": item.bm25_gap_ratio_to_previous,
                            "query_strong_entity": item.query_strong_entity,
                            "relevance": item.relevance_score,
                            "source_quality": item.source_quality_score,
                            "freshness": item.freshness_score,
                            "support_potential": item.support_potential_score,
                            "source_constraint": item.source_constraint_score,
                            "embedding_provider": embedding_trace.provider,
                            "embedding_model": embedding_trace.model,
                            "embedding_dimension": embedding_trace.dimension,
                            "embedding_mode": embedding_trace.mode,
                            "embedding_fallback_used": embedding_trace.fallback_used,
                            "embedding_error": embedding_trace.error,
                            "matched_by": item.matched_by,
                            "llm_rerank_applied": llm_rerank_trace.applied,
                            "filter_reasons": [],
                            "citation_safe": document_citation_safe(item.document),
                            "source_quality_score": document_source_quality_score(item.document),
                            "source_quality_tier": item.document.source_quality_tier,
                            "document_language": item.document.language,
                            "parent_chunk_id": item.chunk.metadata.get("parent_chunk_id"),
                            "toc_matched": item.toc_matched,
                            "toc_match_titles": item.toc_match_titles,
                            "expanded_from_child_count": item.expanded_from_child_count,
                            "expanded_from_child_ids": item.expanded_from_child_ids,
                            "citation_anchor": {
                                "chunk_id": item.chunk.chunk_id,
                                "document_id": item.document.document_id,
                                "url": item.document.canonical_url or item.document.original_url,
                                "title": item.document.title,
                                "page": item.chunk.page_num,
                                "section": item.chunk.section_title,
                                "parent_chunk_id": item.chunk.metadata.get("parent_chunk_id"),
                            },
                        },
                        normalization_method="bm25_rank_based__embedding_minmax",
                    )
                    for item in selected
                ]
            )
        self._write_retrieval_trace_event(
            event_id=event_id,
            run_id=run_id,
            task_id=task_id,
            query=query,
            source_families=effective_source_families,
            source_requirement=source_requirement,
            profile=profile,
            candidate_limit=candidate_limit,
            fts_raw_count=len(fts_raw_matches),
            fts_eligible_count=len(fts_matches),
            fts_rejections=fts_rejections,
            dense_pool_count=len(dense_pool),
            dense_selected_count=len(dense_matches),
            dense_rejections=dense_rejections,
            merged_matches=raw_matches,
            selected=selected,
            embedding_trace=embedding_trace,
            llm_rerank_trace=llm_rerank_trace,
                    toc_trace=toc_trace,
                    section_context_trace=section_context_trace,
                    parent_expansion_trace=parent_expansion_trace,
                    failure_reason=None if selected else "no_selected_candidates",
                )
        return selected

    def _toc_enhance(
        self,
        *,
        query: str,
        matches: list[dict[str, Any]],
        source_families: list[str] | None,
        source_requirement: SourceRequirement | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        trace = {
            "applied": False,
            "top_document_id": None,
            "toc_entry_count": 0,
            "matched_titles": [],
            "added_chunk_ids": [],
        }
        if not self.configurable.enable_toc_enhance or not matches:
            return matches, trace
        top_document = matches[0]["document"]
        toc_entries = self._get_toc_entries(top_document)
        trace["top_document_id"] = top_document.document_id
        trace["toc_entry_count"] = len(toc_entries)
        if not toc_entries:
            return matches, trace
        matched_entries = self._match_toc_with_query(query=query, toc_entries=toc_entries)
        if not matched_entries:
            return matches, trace
        existing_ids = {match["chunk"].chunk_id for match in matches}
        candidate_chunk_ids: list[str] = []
        for entry in matched_entries[: max(1, self.configurable.toc_top_n)]:
            for chunk_id in entry.get("chunk_ids", []):
                if chunk_id not in existing_ids and chunk_id not in candidate_chunk_ids:
                    candidate_chunk_ids.append(str(chunk_id))
        if not candidate_chunk_ids:
            trace["matched_titles"] = [entry["title"] for entry in matched_entries]
            return matches, trace
        raw_chunks = self.store.get_chunks(candidate_chunk_ids[:limit])
        eligible_extra, _ = self._eligible_matches(
            [
                {
                    "chunk": chunk,
                    "document": top_document,
                    "bm25_score": float(max((match["bm25_score"] for match in matches), default=0.0) + 10 + index),
                    "matched_by": ["toc"],
                    "toc_matched": True,
                    "toc_match_titles": [
                        entry["title"]
                        for entry in matched_entries
                        if chunk.chunk_id in entry.get("chunk_ids", [])
                    ],
                }
                for index, chunk in enumerate(raw_chunks)
            ],
            source_families=source_families,
            source_requirement=source_requirement,
            matched_by="toc",
        )
        if not eligible_extra:
            trace["matched_titles"] = [entry["title"] for entry in matched_entries]
            return matches, trace
        trace["applied"] = True
        trace["matched_titles"] = [entry["title"] for entry in matched_entries]
        trace["added_chunk_ids"] = [match["chunk"].chunk_id for match in eligible_extra]
        return self._merge_candidate_matches(matches, eligible_extra), trace

    def _get_toc_entries(self, document: DocumentRecord) -> list[dict[str, Any]]:
        toc_entries = document.metadata.get("toc_entries")
        if not isinstance(toc_entries, list):
            return []
        normalized: list[dict[str, Any]] = []
        for entry in toc_entries:
            if not isinstance(entry, dict):
                continue
            title = " ".join(str(entry.get("title") or "").split()).strip()
            chunk_ids = [str(chunk_id) for chunk_id in entry.get("chunk_ids", []) if chunk_id]
            if not title or not chunk_ids:
                continue
            normalized.append(
                {
                    "title": title,
                    "level": int(entry.get("level") or 1),
                    "page_num": entry.get("page_num"),
                    "section_path": list(entry.get("section_path") or [title]),
                    "chunk_ids": chunk_ids,
                }
            )
        return normalized

    def _match_toc_with_query(
        self,
        *,
        query: str,
        toc_entries: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        ranked_entries: list[tuple[float, dict[str, Any]]] = []
        query_terms = {
            token.lower()
            for token in re.findall(r"[A-Za-z0-9]+", query)
            if len(token) >= 3
        }
        for entry in toc_entries:
            title = entry["title"]
            title_terms = {
                token.lower()
                for token in re.findall(r"[A-Za-z0-9]+", title)
                if len(token) >= 3
            }
            overlap_score = title_entity_overlap_score(query, title)
            lexical_overlap = (
                len(query_terms & title_terms) / max(len(title_terms), 1)
                if query_terms and title_terms
                else 0.0
            )
            score = max(overlap_score, lexical_overlap)
            if score <= 0.0:
                continue
            ranked_entries.append((score, entry))
        ranked_entries.sort(key=lambda item: item[0], reverse=True)
        return [entry for _score, entry in ranked_entries]

    def _section_context_enhance(
        self,
        *,
        matches: list[dict[str, Any]],
        source_families: list[str] | None,
        source_requirement: SourceRequirement | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        trace = {
            "applied": False,
            "added_chunk_ids": [],
            "section_keys": [],
        }
        if not self.configurable.enable_section_context_expansion or not matches:
            return matches, trace
        existing_ids = {match["chunk"].chunk_id for match in matches}
        section_keys: list[tuple[str, tuple[str, ...]]] = []
        for match in matches[: max(1, self.configurable.section_context_top_n * 2)]:
            section_path = self._chunk_section_path(match["chunk"])
            if not section_path:
                continue
            key = (match["chunk"].document_id, section_path)
            if key not in section_keys:
                section_keys.append(key)

        extra_matches: list[dict[str, Any]] = []
        remaining = max(0, min(limit, self.configurable.section_context_top_n))
        for document_id, section_path in section_keys:
            if remaining <= 0:
                break
            siblings = self._same_section_chunks(
                document_id=document_id,
                section_path=section_path,
                existing_ids=existing_ids,
                limit=remaining,
            )
            if not siblings:
                continue
            document = self.store.get_document(document_id)
            if document is None:
                continue
            base_bm25 = float(max((match["bm25_score"] for match in matches), default=0.0))
            eligible_extra, _ = self._eligible_matches(
                [
                    {
                        "chunk": chunk,
                        "document": document,
                        "bm25_score": base_bm25 + 20 + index,
                        "matched_by": ["section_context"],
                        "section_context_matched": True,
                    }
                    for index, chunk in enumerate(siblings)
                ],
                source_families=source_families,
                source_requirement=source_requirement,
                matched_by="section_context",
            )
            for item in eligible_extra:
                chunk_id = item["chunk"].chunk_id
                if chunk_id in existing_ids:
                    continue
                existing_ids.add(chunk_id)
                extra_matches.append(item)
                remaining -= 1
                if remaining <= 0:
                    break

        if not extra_matches:
            return matches, trace
        trace["applied"] = True
        trace["added_chunk_ids"] = [match["chunk"].chunk_id for match in extra_matches]
        trace["section_keys"] = [
            {"document_id": document_id, "section_path": list(section_path)}
            for document_id, section_path in section_keys
        ]
        return self._merge_candidate_matches(matches, extra_matches), trace

    def _same_section_chunks(
        self,
        *,
        document_id: str,
        section_path: tuple[str, ...],
        existing_ids: set[str],
        limit: int,
    ) -> list[EvidenceChunkRecord]:
        siblings: list[EvidenceChunkRecord] = []
        for chunk in self.store.get_chunks_by_document(document_id):
            if chunk.chunk_id in existing_ids:
                continue
            if chunk.metadata.get("chunk_level") == "parent":
                continue
            if self._chunk_section_path(chunk) != section_path:
                continue
            siblings.append(chunk)
            if len(siblings) >= limit:
                break
        return siblings

    @staticmethod
    def _chunk_section_path(chunk: EvidenceChunkRecord) -> tuple[str, ...]:
        raw_path = chunk.metadata.get("section_path")
        if isinstance(raw_path, list) and raw_path:
            return tuple(str(item) for item in raw_path if str(item).strip())
        if chunk.section_title:
            return (chunk.section_title,)
        return ()

    def _table_visual_intent_boost(
        self,
        *,
        query: str,
        chunk_metadata: dict[str, Any],
    ) -> tuple[float, list[str]]:
        if not self.configurable.enable_table_visual_intent_boost:
            return 0.0, []
        query_lower = query.lower()
        table_terms = (
            "table",
            "tabular",
            "spreadsheet",
            "csv",
            "excel",
            "row",
            "column",
            "表",
            "表格",
            "行",
            "列",
        )
        visual_terms = (
            "figure",
            "fig.",
            "chart",
            "diagram",
            "image",
            "plot",
            "graph",
            "visual",
            "图",
            "图片",
            "图表",
            "曲线",
            "示意图",
        )
        metric_terms = (
            "metric",
            "trend",
            "compare",
            "comparison",
            "percentage",
            "percent",
            "rate",
            "score",
            "数据",
            "指标",
            "趋势",
            "对比",
            "比较",
            "百分比",
            "数值",
        )
        wants_table = any(term in query_lower for term in table_terms)
        wants_visual = any(term in query_lower for term in visual_terms)
        wants_metrics = any(term in query_lower for term in metric_terms)
        if not (wants_table or wants_visual or wants_metrics):
            return 0.0, []

        reasons: list[str] = []
        boost = 0.0
        max_boost = max(0.0, float(self.configurable.table_visual_intent_boost_weight))
        has_table = (
            int(chunk_metadata.get("table_count") or 0) > 0
            or bool(chunk_metadata.get("table_rows"))
            or bool(chunk_metadata.get("table_columns"))
        )
        has_visual = (
            bool(chunk_metadata.get("has_visual"))
            or int(chunk_metadata.get("image_count") or 0) > 0
            or bool(chunk_metadata.get("visual_payloads"))
            or bool(chunk_metadata.get("visual_kinds"))
        )
        has_metrics = bool(
            chunk_metadata.get("visual_data_points")
            or chunk_metadata.get("visible_text")
            or chunk_metadata.get("table_rows")
        )
        if wants_table and has_table:
            boost += max_boost * 1.6
            reasons.append("table_intent")
        if wants_visual and has_visual:
            boost += max_boost * 1.6
            reasons.append("visual_intent")
        if wants_metrics and (has_table or has_visual or has_metrics):
            boost += max_boost
            reasons.append("metric_intent")
        if not reasons and has_structured_evidence(chunk_metadata) and wants_metrics:
            boost += max_boost * 0.8
            reasons.append("structured_metric_intent")
        return min(max_boost * 3.0, boost), reasons

    @staticmethod
    def _token_feature_boost(
        *,
        query: str,
        chunk: EvidenceChunkRecord,
    ) -> tuple[float, list[str]]:
        payload = retrieval_text_from_chunk(chunk)
        features = payload.get("token_features")
        if not isinstance(features, dict):
            return 0.0, []
        query_payload = AgentXRetrievalTokenizer(max_ngrams_per_run=32).tokenize(query)
        query_tokens = {
            token
            for token in [*query_payload.tokens, *query_payload.fine_tokens]
            if token
        }
        if not query_tokens:
            return 0.0, []
        weighted_fields = {
            "important_tks": 0.050,
            "title_tks": 0.035,
            "title_sm_tks": 0.025,
            "section_tks": 0.025,
            "table_tks": 0.030,
            "visual_tks": 0.030,
            "numeric_tks": 0.025,
            "entity_tks": 0.020,
            "content_sm_ltks": 0.010,
        }
        score = 0.0
        reasons: list[str] = []
        denominator = max(1, min(4, len(query_tokens)))
        for field_name, weight in weighted_fields.items():
            raw_values = features.get(field_name)
            if not isinstance(raw_values, list):
                continue
            values = {str(value).strip().lower() for value in raw_values if value}
            overlap = sorted(query_tokens & values)
            if not overlap:
                continue
            score += weight * min(1.0, len(overlap) / denominator)
            reasons.append(f"{field_name}:{'/'.join(overlap[:4])}")
        return min(0.12, score), reasons

    def _expand_to_parents(
        self,
        scored: list[ChunkRetrievalMatch],
    ) -> tuple[list[ChunkRetrievalMatch], dict[str, Any]]:
        trace = {
            "applied": False,
            "replaced_child_chunk_ids": [],
            "added_parent_chunk_ids": [],
        }
        if not self.configurable.enable_parent_expansion or not scored:
            return scored, trace

        parent_aggregates: dict[str, ChunkRetrievalMatch] = {}
        passthrough: list[ChunkRetrievalMatch] = []
        replaced_child_ids: list[str] = []

        for item in scored:
            parent_chunk_id = str(item.chunk.metadata.get("parent_chunk_id") or "").strip()
            if not parent_chunk_id:
                passthrough.append(item)
                continue
            parent_chunk = self.store.get_chunk(parent_chunk_id)
            if parent_chunk is None:
                passthrough.append(item)
                continue
            parent_document = self.store.get_document(parent_chunk.document_id) or item.document
            replaced_child_ids.append(item.chunk.chunk_id)
            existing = parent_aggregates.get(parent_chunk_id)
            if existing is None or item.final_score > existing.final_score:
                parent_aggregates[parent_chunk_id] = ChunkRetrievalMatch(
                    chunk=parent_chunk,
                    document=parent_document,
                    bm25_score=item.bm25_score,
                    bm25_raw=item.bm25_raw,
                    embedding_score=item.embedding_score,
                    bm25_rrf_score=item.bm25_rrf_score,
                    embedding_rrf_score=item.embedding_rrf_score,
                    title_entity_score=item.title_entity_score,
                    final_score=item.final_score,
                    relevance_score=item.relevance_score,
                    support_potential_score=item.support_potential_score,
                    source_quality_score=item.source_quality_score,
                    source_constraint_score=item.source_constraint_score,
                    freshness_score=item.freshness_score,
                    rank=0,
                    rationale=f"Expanded parent chunk from child evidence. {item.rationale}",
                    matched_by=sorted(set([*item.matched_by, "parent_expansion"])),
                    title_entity_gate_pass=item.title_entity_gate_pass,
                    title_entity_adjacent_promotion=item.title_entity_adjacent_promotion,
                    title_entity_gate_reasons=list(item.title_entity_gate_reasons),
                    bm25_gap_ratio_to_previous=item.bm25_gap_ratio_to_previous,
                    query_strong_entity=item.query_strong_entity,
                    toc_matched=item.toc_matched,
                    toc_match_titles=list(item.toc_match_titles),
                    expanded_from_child_count=1,
                    expanded_from_child_ids=[item.chunk.chunk_id],
                    intent_boost_score=item.intent_boost_score,
                    token_feature_score=item.token_feature_score,
                    token_feature_reasons=list(item.token_feature_reasons),
                )
                continue
            existing.bm25_score = max(existing.bm25_score, item.bm25_score)
            existing.embedding_score = max(existing.embedding_score, item.embedding_score)
            existing.bm25_rrf_score = max(existing.bm25_rrf_score, item.bm25_rrf_score)
            existing.embedding_rrf_score = max(existing.embedding_rrf_score, item.embedding_rrf_score)
            existing.title_entity_score = max(existing.title_entity_score, item.title_entity_score)
            existing.final_score = max(existing.final_score, item.final_score)
            existing.relevance_score = max(existing.relevance_score, item.relevance_score)
            existing.support_potential_score = max(existing.support_potential_score, item.support_potential_score)
            existing.source_quality_score = max(existing.source_quality_score, item.source_quality_score)
            existing.source_constraint_score = max(existing.source_constraint_score, item.source_constraint_score)
            existing.freshness_score = max(existing.freshness_score, item.freshness_score)
            existing.intent_boost_score = max(existing.intent_boost_score, item.intent_boost_score)
            existing.token_feature_score = max(
                existing.token_feature_score,
                item.token_feature_score,
            )
            existing.token_feature_reasons = sorted(
                set([*existing.token_feature_reasons, *item.token_feature_reasons])
            )
            existing.matched_by = sorted(set([*existing.matched_by, *item.matched_by, "parent_expansion"]))
            existing.toc_matched = existing.toc_matched or item.toc_matched
            existing.toc_match_titles = sorted(set([*existing.toc_match_titles, *item.toc_match_titles]))
            existing.expanded_from_child_count += 1
            if item.chunk.chunk_id not in existing.expanded_from_child_ids:
                existing.expanded_from_child_ids.append(item.chunk.chunk_id)

        if not parent_aggregates:
            return scored, trace
        trace["applied"] = True
        trace["replaced_child_chunk_ids"] = replaced_child_ids
        trace["added_parent_chunk_ids"] = list(parent_aggregates.keys())
        return [*passthrough, *parent_aggregates.values()], trace

    def _ranking_profile(
        self,
        profile_override: str | None = None,
    ) -> RetrievalRankingProfile:
        configured = str(profile_override or self.configurable.retrieval_ranking_profile or "").strip()
        if configured == "auto":
            if self.configurable.enable_llm_reranker:
                return RetrievalRankingProfile.HYBRID_WITH_RERANKER
            return (
                RetrievalRankingProfile.HYBRID_RRF_DENSE_80
                if self.configurable.enable_hybrid_retrieval
                else RetrievalRankingProfile.FTS_ONLY
            )
        try:
            return RetrievalRankingProfile(configured)
        except ValueError:
            return (
                RetrievalRankingProfile.HYBRID_CURRENT
                if self.configurable.enable_hybrid_retrieval
                else RetrievalRankingProfile.FTS_ONLY
            )

    def _embedding_input_max_chars(self, purpose: str | None) -> int:
        if purpose == "claim_verifier_binding":
            return self.configurable.red_blue_claim_dense_query_max_chars + 300
        if purpose == "user_query":
            return 3000
        return 6000

    def _validate_embedding_input(self, text: str, purpose: str | None) -> None:
        normalized = text or ""
        if not normalized.strip():
            raise EmbeddingProviderInvalidInputError("Empty embedding input")
        max_chars = self._embedding_input_max_chars(purpose)
        if len(normalized) > max_chars:
            raise EmbeddingInputTooLongError(
                length=len(normalized),
                max_length=max_chars,
                purpose=purpose,
            )

    def _final_score(
        self,
        *,
        profile: RetrievalRankingProfile,
        bm25_score: float,
        embedding_score: float,
        bm25_rrf_score: float,
        embedding_rrf_score: float,
        title_entity_score: float,
        support_potential_score: float,
        source_quality_score: float,
        source_constraint_score: float,
        freshness_score: float,
        embedding_is_mock: bool,
        evaluation_rationale: str,
        title_entity_gate_pass: bool = False,
    ) -> tuple[float, str]:
        if profile == RetrievalRankingProfile.FTS_ONLY:
            return bm25_score, "FTS/BM25 rank-only retrieval."
        if profile == RetrievalRankingProfile.DENSE_ONLY:
            return embedding_score, "Dense embedding rank-only retrieval."
        if profile == RetrievalRankingProfile.BM25_EMBEDDING:
            return (
                (0.70 * bm25_score) + (0.30 * embedding_score),
                "BM25 + embedding ablation profile.",
            )
        if profile == RetrievalRankingProfile.BM25_SUPPORT_POTENTIAL:
            return (
                (0.80 * bm25_score) + (0.20 * support_potential_score),
                "BM25 + support-potential ablation profile.",
            )
        if profile == RetrievalRankingProfile.BM25_SOURCE_QUALITY:
            return (
                (0.80 * bm25_score) + (0.20 * source_quality_score),
                "BM25 + source-quality ablation profile.",
            )
        if profile == RetrievalRankingProfile.BEIR_BM25_STRONG:
            return (
                (0.94 * bm25_score)
                + (0.03 * embedding_score)
                + (0.02 * support_potential_score)
                + (0.01 * source_quality_score),
                "BEIR/SciFact BM25-strong profile with dense and quality as weak tie-breakers. "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST:
            return (
                (0.94 * bm25_score)
                + (0.05 * title_entity_score)
                + (0.01 * support_potential_score),
                "BEIR/SciFact title-entity boost profile without dense retrieval. "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST:
            return (
                bm25_score,
                (
                    "BEIR/SciFact gated title-entity boost over FTS-only ranking. "
                    "Boost applies only when the query has strong entities, title overlap is high, "
                    "and the BM25 gap to the previous result is near-tie, in which case only an "
                    "adjacent one-position promotion is allowed. "
                    + evaluation_rationale
                ),
            )
        if profile == RetrievalRankingProfile.HYBRID_RRF_EQUAL:
            return (
                (0.50 * bm25_rrf_score) + (0.50 * embedding_rrf_score),
                "Equal-weight reciprocal rank fusion over BM25 and dense rankings.",
            )
        if profile == RetrievalRankingProfile.HYBRID_RRF_BM25_BOOST:
            return (
                (0.70 * bm25_rrf_score) + (0.30 * embedding_rrf_score),
                "BM25-boosted reciprocal rank fusion over sparse and dense rankings.",
            )
        if profile == RetrievalRankingProfile.HYBRID_RRF_DENSE_BOOST:
            return (
                (0.40 * bm25_rrf_score) + (0.60 * embedding_rrf_score),
                "Dense-boosted reciprocal rank fusion over sparse and dense rankings.",
            )
        if profile == RetrievalRankingProfile.HYBRID_RRF_DENSE_80:
            return (
                (0.20 * bm25_rrf_score) + (0.80 * embedding_rrf_score),
                "Strong dense-heavy RRF fusion (80% dense, 20% BM25).",
            )
        if profile == RetrievalRankingProfile.HYBRID_WITH_RERANKER:
            return (
                (0.20 * bm25_rrf_score) + (0.80 * embedding_rrf_score),
                "Strong dense-heavy RRF fusion with optional LLM reranker layer.",
            )
        if profile == RetrievalRankingProfile.HYBRID_CALIBRATED_DENSE_50:
            return (
                (0.45 * bm25_score)
                + (0.45 * embedding_score)
                + (0.05 * support_potential_score)
                + (0.05 * source_quality_score),
                "Equal-weight calibrated fusion with auxiliary quality signals. "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.HYBRID_CALIBRATED_DENSE_60:
            return (
                (0.35 * bm25_score)
                + (0.55 * embedding_score)
                + (0.05 * support_potential_score)
                + (0.05 * source_quality_score),
                "Dense-leaning calibrated fusion (60% dense, 35% BM25). "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.HYBRID_CALIBRATED_DENSE_70:
            return (
                (0.25 * bm25_score)
                + (0.65 * embedding_score)
                + (0.05 * support_potential_score)
                + (0.05 * source_quality_score),
                "Dense-heavy calibrated fusion (70% dense, 25% BM25). "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.HYBRID_CALIBRATED_DENSE_80:
            return (
                (0.15 * bm25_score)
                + (0.75 * embedding_score)
                + (0.05 * support_potential_score)
                + (0.05 * source_quality_score),
                "Very dense-heavy calibrated fusion (80% dense, 15% BM25). "
                + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.HYBRID_STATIC_ACADEMIC:
            if embedding_is_mock:
                score = (
                    (0.75 * bm25_score)
                    + (0.15 * support_potential_score)
                    + (0.05 * source_constraint_score)
                    + (0.05 * source_quality_score)
                )
            else:
                score = (
                    (0.60 * bm25_score)
                    + (0.20 * embedding_score)
                    + (0.10 * support_potential_score)
                    + (0.05 * source_constraint_score)
                    + (0.05 * source_quality_score)
                )
            return score, "Static academic hybrid profile. " + evaluation_rationale
        if profile == RetrievalRankingProfile.HYBRID_WEB_RESEARCH:
            return (
                (0.40 * bm25_score)
                + (0.20 * embedding_score)
                + (0.15 * source_quality_score)
                + (0.10 * freshness_score)
                + (0.10 * support_potential_score)
                + (0.05 * source_constraint_score),
                "Web research hybrid profile. " + evaluation_rationale,
            )
        if profile == RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE:
            return (
                (0.45 * bm25_score)
                + (0.20 * embedding_score)
                + (0.20 * source_constraint_score)
                + (0.10 * source_quality_score)
                + (0.05 * support_potential_score),
                "Official source hybrid profile. " + evaluation_rationale,
            )
        score = (
            (0.30 * max(bm25_score, embedding_score))
            + (0.20 * support_potential_score)
            + (0.15 * source_quality_score)
            + (0.10 * source_constraint_score)
            + (0.10 * freshness_score)
            + (0.10 * bm25_score)
            + 0.05
        )
        return (
            score,
            f"{profile.value} combines relevance, support potential, source quality, "
            "source constraints, freshness, and sparse diversity proxy. "
            + evaluation_rationale,
        )

    def _embedding_scores(
        self,
        *,
        query: str,
        chunks: list[EvidenceChunkRecord],
    ) -> EmbeddingScoreTrace:
        if not chunks:
            return EmbeddingScoreTrace(
                scores_by_index={},
                scores_by_chunk_id={},
                provider=None,
                model=None,
                dimension=None,
                is_mock=None,
                mode="none",
                fallback_used=False,
                cache_hit_count=0,
                cache_miss_count=0,
            )

        query_embedding, chunk_embeddings, metadata = _run_async_sync(
            self._embed_query_and_chunks_with_cache(query=query, chunks=chunks),
            timeout=max(1.0, float(self.configurable.embedding_timeout) + 5.0),
        )
        self._raise_if_mock_embedding_disallowed(metadata)
        provider = str(metadata.get("embedding_provider") or "unknown")
        model = str(metadata.get("embedding_model") or "unknown")
        dimension = int(metadata.get("embedding_dimension") or 0)
        is_mock = provider == "mock"

        scores_by_index = {
                index: max(
                    0.0,
                    cosine_similarity(
                        query_embedding,
                        embedding,
                    ),
                )
                for index, embedding in enumerate(chunk_embeddings)
        }
        scores_by_chunk_id = {
            chunk.chunk_id: scores_by_index[index]
            for index, chunk in enumerate(chunks)
            if index in scores_by_index
        }

        return EmbeddingScoreTrace(
            scores_by_index=scores_by_index,
            scores_by_chunk_id=scores_by_chunk_id,
            provider=provider,
            model=model,
            dimension=dimension,
            is_mock=is_mock,
            mode=str(metadata.get("embedding_mode") or "unknown"),
            fallback_used=bool(metadata.get("embedding_fallback_used")),
            error=metadata.get("embedding_error"),
            cache_hit_count=int(metadata.get("embedding_cache_hits") or 0),
            cache_miss_count=int(metadata.get("embedding_cache_misses") or 0),
        )

    def rerank_matches_by_embedding(
        self,
        *,
        query: str,
        matches: list[ChunkRetrievalMatch],
        limit: int,
        purpose: str | None = None,
    ) -> list[ChunkRetrievalMatch]:
        """Dense-rerank an already bounded candidate set."""

        if not matches:
            return []
        self._validate_embedding_input(query, purpose)
        safe_matches = [
            match
            for match in matches
            if len(embedding_text_for_chunk(match.chunk)) <= self.configurable.embedding_max_input_chars
        ]
        if not safe_matches:
            raise EmbeddingProviderInvalidInputError(
                "No bounded candidates are small enough for embedding rerank"
            )
        embedding_trace = self._embedding_scores(
            query=query,
            chunks=[match.chunk for match in safe_matches],
        )
        for match in safe_matches:
            score = embedding_trace.scores_by_chunk_id.get(match.chunk.chunk_id, 0.0)
            match.embedding_score = score
            match.relevance_score = max(match.relevance_score, score)
            match.final_score = max(match.final_score, score)
            if "dense_rerank" not in match.matched_by:
                match.matched_by = [*match.matched_by, "dense_rerank"]
            match.rationale = f"Dense-reranked bounded verifier candidate. {match.rationale}"
        return sorted(
            safe_matches,
            key=lambda item: (item.embedding_score, item.final_score),
            reverse=True,
        )[: max(1, limit)]

    def _raise_if_mock_embedding_disallowed(
        self,
        metadata: dict[str, Any],
    ) -> None:
        """Fail dense retrieval when it silently degrades to mock embeddings."""

        if not self.configurable.disable_embedding_when_mock:
            return
        configured_provider = str(self.configurable.embedding_provider or "").strip().lower()
        if configured_provider == "mock":
            return
        actual_provider = str(metadata.get("embedding_provider") or "").strip().lower()
        embedding_mode = str(metadata.get("embedding_mode") or "").strip().lower()
        if actual_provider != "mock" and embedding_mode != "mock":
            return
        error_detail = metadata.get("embedding_error") or "No provider error detail was recorded."
        if any(
            token in str(error_detail)
            for token in (
                "InvalidParameter",
                "input length",
                "maximum context",
                "Range of input length",
            )
        ):
            raise EmbeddingProviderInvalidInputError(str(error_detail))
        raise MockEmbeddingDisabledError(
            "Dense retrieval resolved to mock embeddings while "
            "disable_embedding_when_mock=True. Configure a real embedding provider "
            f"or explicitly allow mock fallback. Original embedding error: {error_detail}"
        )

    @staticmethod
    def _skipped_embedding_trace(mode: str) -> EmbeddingScoreTrace:
        return EmbeddingScoreTrace(
            scores_by_index={},
            scores_by_chunk_id={},
            provider=None,
            model=None,
            dimension=None,
            is_mock=None,
            mode=mode,
            fallback_used=False,
            cache_hit_count=0,
            cache_miss_count=0,
        )

    async def _embed_query_and_chunks_with_cache(
        self,
        *,
        query: str,
        chunks: list[EvidenceChunkRecord],
    ) -> tuple[list[float], list[list[float]], dict[str, Any]]:
        chunk_ids = [chunk.chunk_id for chunk in chunks]
        embedding_texts = [embedding_text_for_chunk(chunk) for chunk in chunks]
        embedding_text_hashes = {
            chunk.chunk_id: embedding_text_hash_for_chunk(chunk)
            for chunk in chunks
        }
        created_at = datetime.now(UTC).isoformat()
        cache_hits = 0
        cache_misses = 0

        try:
            primary_provider = create_embedding_provider(self.configurable)
        except Exception as exc:
            fallback_provider = _create_safe_fallback_embedding_provider(self.configurable)
            try:
                vectors = await fallback_provider.embed_texts(
                    [query, *embedding_texts]
                )
                query_embedding = vectors[0] if vectors else []
                chunk_embeddings = vectors[1:]
                metadata = {
                    "embedding_mode": "fallback",
                    "embedding_provider": fallback_provider.provider_name,
                    "embedding_model": fallback_provider.model_name,
                    "embedding_dimension": len(query_embedding),
                    "embedding_fallback_used": True,
                    "embedding_error": str(exc),
                    "embedding_cache_hits": 0,
                    "embedding_cache_misses": len(chunks),
                }
                if self._should_persist_chunk_embeddings(metadata):
                    self.store.write_chunk_embeddings(
                        [
                            ChunkEmbeddingRecord(
                                chunk_id=chunk.chunk_id,
                                embedding_provider=fallback_provider.provider_name,
                                embedding_model=fallback_provider.model_name,
                                embedding_dimension=len(vector),
                                vector=vector,
                                created_at=created_at,
                                embedding_text_hash=embedding_text_hashes.get(chunk.chunk_id),
                            )
                            for chunk, vector in zip(chunks, chunk_embeddings, strict=False)
                        ]
                    )
                return query_embedding, chunk_embeddings, metadata
            finally:
                await fallback_provider.aclose()

        fallback_provider = _create_safe_fallback_embedding_provider(self.configurable)
        try:
            query_embedding = await primary_provider.embed_query(query)
            provider = primary_provider.provider_name
            model = primary_provider.model_name
            cached_embeddings = self.store.get_chunk_embeddings(
                chunk_ids,
                provider,
                model,
                embedding_text_hashes=embedding_text_hashes,
            )
            cache_hits = len(cached_embeddings)
            missing_chunks = [
                chunk for chunk in chunks if chunk.chunk_id not in cached_embeddings
            ]
            cache_misses = len(missing_chunks)
            missing_vectors_by_id: dict[str, list[float]] = {}
            if missing_chunks:
                missing_texts = [
                    embedding_text_for_chunk(chunk)
                    for chunk in missing_chunks
                ]
                missing_vectors = await primary_provider.embed_texts(
                    missing_texts
                )
                missing_vectors_by_id = {
                    chunk.chunk_id: vector
                    for chunk, vector in zip(missing_chunks, missing_vectors, strict=False)
                }
                self.store.write_chunk_embeddings(
                    [
                        ChunkEmbeddingRecord(
                            chunk_id=chunk.chunk_id,
                            embedding_provider=provider,
                            embedding_model=model,
                            embedding_dimension=len(vector),
                            vector=vector,
                            created_at=created_at,
                            embedding_text_hash=embedding_text_hashes.get(chunk.chunk_id),
                        )
                        for chunk, vector in zip(missing_chunks, missing_vectors, strict=False)
                    ]
                )
            chunk_embeddings = [
                cached_embeddings.get(chunk.chunk_id)
                or missing_vectors_by_id[chunk.chunk_id]
                for chunk in chunks
            ]
            return query_embedding, chunk_embeddings, {
                "embedding_mode": (
                    "real" if primary_provider.provider_name != "mock" else "mock"
                ),
                "embedding_provider": provider,
                "embedding_model": model,
                "embedding_dimension": len(query_embedding),
                "embedding_fallback_used": False,
                "embedding_error": None,
                "embedding_cache_hits": cache_hits,
                "embedding_cache_misses": cache_misses,
            }
        except Exception as exc:
            vectors, metadata = await embed_with_fallback(
                texts=[query, *embedding_texts],
                primary_provider=primary_provider,
                fallback_provider=fallback_provider,
            )
            query_embedding = vectors[0] if vectors else []
            chunk_embeddings = vectors[1:]
            provider = str(metadata.get("embedding_provider") or "unknown")
            model = str(metadata.get("embedding_model") or "unknown")
            if self._should_persist_chunk_embeddings(metadata):
                self.store.write_chunk_embeddings(
                    [
                        ChunkEmbeddingRecord(
                            chunk_id=chunk.chunk_id,
                            embedding_provider=provider,
                            embedding_model=model,
                            embedding_dimension=len(vector),
                            vector=vector,
                            created_at=created_at,
                            embedding_text_hash=embedding_text_hashes.get(chunk.chunk_id),
                        )
                        for chunk, vector in zip(chunks, chunk_embeddings, strict=False)
                    ]
                )
            metadata["embedding_cache_hits"] = 0
            metadata["embedding_cache_misses"] = len(chunks)
            metadata["embedding_error"] = metadata.get("embedding_error") or str(exc)
            return query_embedding, chunk_embeddings, metadata
        finally:
            # embed_with_fallback closes providers in its own finally block.
            if fallback_provider is not primary_provider:
                try:
                    await fallback_provider.aclose()
                except Exception:
                    pass
            try:
                await primary_provider.aclose()
            except Exception:
                pass

    async def _embed_texts_with_config(self, texts: list[str]) -> tuple[list[list[float]], dict[str, Any]]:
        try:
            primary_provider = create_embedding_provider(self.configurable)
        except Exception as exc:
            fallback_provider = _create_safe_fallback_embedding_provider(self.configurable)
            try:
                vectors = await fallback_provider.embed_texts(texts)
                return vectors, {
                    "embedding_mode": "fallback",
                    "embedding_provider": fallback_provider.provider_name,
                    "embedding_model": fallback_provider.model_name,
                    "embedding_dimension": len(vectors[0]) if vectors else 0,
                    "embedding_fallback_used": True,
                    "embedding_error": str(exc),
                }
            finally:
                await fallback_provider.aclose()
        fallback_provider = _create_safe_fallback_embedding_provider(self.configurable)
        return await embed_with_fallback(
            texts=texts,
            primary_provider=primary_provider,
            fallback_provider=fallback_provider,
        )

    def _should_persist_chunk_embeddings(self, metadata: dict[str, Any]) -> bool:
        provider = str(metadata.get("embedding_provider") or "").strip().lower()
        mode = str(metadata.get("embedding_mode") or "").strip().lower()
        if provider == "mock" or mode == "mock":
            return not self.configurable.disable_embedding_when_mock
        return True

    def _eligible_matches(
        self,
        matches: list[dict[str, Any]],
        *,
        source_families: list[str] | None,
        source_requirement: SourceRequirement | None,
        matched_by: str,
    ) -> tuple[list[dict[str, Any]], CandidateFilterTrace]:
        eligible: list[dict[str, Any]] = []
        rejected_count = 0
        rejected_reasons: dict[str, int] = {}
        rejected_examples: list[dict[str, Any]] = []
        for match in matches:
            document = match["document"]
            reasons: list[str] = []
            if source_families and document.source_family not in source_families:
                reasons.append("source_family_prefilter_mismatch")
            if not is_chunk_writer_eligible(chunk=match["chunk"], document=document):
                reasons.append("chunk_not_writer_eligible")
            reasons.extend(document_source_filter_reasons(document, source_requirement))
            if reasons:
                rejected_count += 1
                self._record_rejection_example(
                    examples=rejected_examples,
                    reason_counts=rejected_reasons,
                    chunk=match["chunk"],
                    document=document,
                    matched_by=matched_by,
                    reasons=reasons,
                )
                continue
            payload = dict(match)
            payload["matched_by"] = [matched_by]
            eligible.append(payload)
        return eligible, CandidateFilterTrace(
            rejected_count=rejected_count,
            reasons=rejected_reasons,
            examples=rejected_examples,
        )

    def _dense_pool_matches(
        self,
        *,
        source_families: list[str] | None,
        source_requirement: SourceRequirement | None,
    ) -> tuple[list[dict[str, Any]], CandidateFilterTrace]:
        matches: list[dict[str, Any]] = []
        rejected_count = 0
        rejected_reasons: dict[str, int] = {}
        rejected_examples: list[dict[str, Any]] = []
        documents_by_id: dict[str, DocumentRecord | None] = {}
        for chunk in self.store.list_chunks():
            if chunk.document_id not in documents_by_id:
                documents_by_id[chunk.document_id] = self.store.get_document(chunk.document_id)
            document = documents_by_id[chunk.document_id]
            if document is None:
                rejected_count += 1
                rejected_reasons["missing_document"] = rejected_reasons.get("missing_document", 0) + 1
                continue
            reasons: list[str] = []
            if source_families and document.source_family not in source_families:
                reasons.append("source_family_prefilter_mismatch")
            if not is_chunk_writer_eligible(chunk=chunk, document=document):
                reasons.append("chunk_not_writer_eligible")
            if len(embedding_text_for_chunk(chunk)) > self.configurable.embedding_max_input_chars:
                reasons.append("chunk_too_large_for_embedding")
            reasons.extend(document_source_filter_reasons(document, source_requirement))
            if reasons:
                rejected_count += 1
                self._record_rejection_example(
                    examples=rejected_examples,
                    reason_counts=rejected_reasons,
                    chunk=chunk,
                    document=document,
                    matched_by="dense",
                    reasons=reasons,
                )
                continue
            matches.append(
                {
                    "chunk": chunk,
                    "document": document,
                    "bm25_score": 0.0,
                    "matched_by": ["dense"],
                }
            )
        return matches, CandidateFilterTrace(
            rejected_count=rejected_count,
            reasons=rejected_reasons,
            examples=rejected_examples,
        )

    def _select_dense_matches(
        self,
        matches: list[dict[str, Any]],
        *,
        embedding_trace: EmbeddingScoreTrace,
        limit: int,
    ) -> list[dict[str, Any]]:
        ranked = sorted(
            matches,
            key=lambda match: embedding_trace.scores_by_chunk_id.get(
                match["chunk"].chunk_id,
                0.0,
            ),
            reverse=True,
        )
        return ranked[: max(1, limit)]

    def _merge_candidate_matches(
        self,
        *candidate_lists: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for candidates in candidate_lists:
            for candidate in candidates:
                chunk_id = candidate["chunk"].chunk_id
                if chunk_id not in merged:
                    merged[chunk_id] = dict(candidate)
                    merged[chunk_id]["matched_by"] = list(candidate.get("matched_by") or [])
                    continue
                existing = merged[chunk_id]
                existing["bm25_score"] = min(
                    float(existing.get("bm25_score") or 0.0),
                    float(candidate.get("bm25_score") or 0.0),
                )
                existing_matched_by = set(existing.get("matched_by") or [])
                existing_matched_by.update(candidate.get("matched_by") or [])
                existing["matched_by"] = sorted(existing_matched_by)
        return list(merged.values())

    @staticmethod
    def _apply_gated_title_entity_promotions(
        scored: list[ChunkRetrievalMatch],
    ) -> list[ChunkRetrievalMatch]:
        """Allow only a single adjacent promotion for gated title/entity matches."""

        adjusted = list(scored)
        for index in range(1, len(adjusted)):
            current = adjusted[index]
            previous = adjusted[index - 1]
            if not current.title_entity_gate_pass:
                continue
            if current.title_entity_score <= previous.title_entity_score:
                continue
            current.final_score = previous.final_score + 1e-6
            current.title_entity_adjacent_promotion = True
        return adjusted

    def _apply_llm_reranker(
        self,
        *,
        query: str,
        selected: list[ChunkRetrievalMatch],
    ) -> tuple[list[ChunkRetrievalMatch], LLMRerankTrace]:
        if not selected:
            return selected, LLMRerankTrace(applied=False)
        api_key = self.configurable.llm_reranker_api_key or os.getenv("DASHSCOPE_API_KEY")
        top_n = min(self.configurable.llm_reranker_top_n, len(selected))
        if not api_key:
            return selected, LLMRerankTrace(
                applied=False,
                model=self.configurable.llm_reranker_model,
                top_n=top_n,
                excerpt_chars=self.configurable.llm_reranker_excerpt_chars,
                error="missing_api_key",
            )
        try:
            return _run_async_sync(
                self._llm_rerank_selected(
                    query=query,
                    selected=selected,
                    api_key=api_key,
                )
            )
        except Exception as exc:
            return selected, LLMRerankTrace(
                applied=False,
                model=self.configurable.llm_reranker_model,
                top_n=top_n,
                excerpt_chars=self.configurable.llm_reranker_excerpt_chars,
                error=str(exc),
            )

    async def _llm_rerank_selected(
        self,
        *,
        query: str,
        selected: list[ChunkRetrievalMatch],
        api_key: str,
    ) -> tuple[list[ChunkRetrievalMatch], LLMRerankTrace]:
        top_n = min(self.configurable.llm_reranker_top_n, len(selected))
        excerpt_chars = self.configurable.llm_reranker_excerpt_chars
        head = list(selected[:top_n])
        tail = list(selected[top_n:])
        client = AsyncOpenAI(
            api_key=api_key,
            base_url=self.configurable.llm_reranker_api_base_url,
            timeout=self.configurable.llm_reranker_timeout_seconds,
        )
        try:
            prompt = self._build_llm_rerank_prompt(
                query=query,
                selected=head,
                excerpt_chars=excerpt_chars,
            )
            started = datetime.now(UTC)
            response = await client.chat.completions.create(
                model=self.configurable.llm_reranker_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=self.configurable.llm_reranker_max_tokens,
            )
            content = response.choices[0].message.content or ""
            reordered_head = self._reorder_selected_from_text(head, content)
            latency = (datetime.now(UTC) - started).total_seconds()
            return reordered_head + tail, LLMRerankTrace(
                applied=True,
                model=self.configurable.llm_reranker_model,
                top_n=top_n,
                excerpt_chars=excerpt_chars,
                raw_response=content,
                latency_seconds=round(latency, 3),
            )
        finally:
            await client.close()

    @staticmethod
    def _reorder_selected_from_text(
        selected: list[ChunkRetrievalMatch],
        raw_text: str,
    ) -> list[ChunkRetrievalMatch]:
        selected_by_doc_id = {
            item.document.document_id: item for item in selected
        }
        normalized_text = raw_text.replace("\n", ",")
        explicit_ids = re.findall(r"doc_id\s*=\s*([A-Za-z0-9_:-]+)", normalized_text)
        if explicit_ids:
            proposed_ids = [
                doc_id for doc_id in explicit_ids if doc_id in selected_by_doc_id
            ]
        else:
            proposed_ids = [
                token
                for token in re.findall(r"[A-Za-z0-9_:-]+", normalized_text)
                if token in selected_by_doc_id
            ]
        seen: set[str] = set()
        reordered: list[ChunkRetrievalMatch] = []
        for doc_id in proposed_ids:
            if doc_id in seen:
                continue
            seen.add(doc_id)
            reordered.append(selected_by_doc_id[doc_id])
        reordered.extend(
            item for item in selected if item.document.document_id not in seen
        )
        return reordered

    @staticmethod
    def _build_llm_rerank_prompt(
        *,
        query: str,
        selected: list[ChunkRetrievalMatch],
        excerpt_chars: int,
    ) -> str:
        lines = [
            "Rerank the candidate scientific documents for retrieval relevance.",
            "Return only one line.",
            "Return only a comma-separated list of doc ids from most relevant to least relevant.",
            "",
            f"Query: {query}",
            "",
            "Candidates:",
        ]
        for index, item in enumerate(selected, start=1):
            title = (item.document.title or "").strip()
            excerpt = item.chunk.text.replace("\n", " ").strip()[:excerpt_chars]
            lines.extend(
                [
                    f"{index}. doc_id={item.document.document_id}",
                    f"Title: {title}",
                    f"Excerpt: {excerpt}",
                    "",
                ]
            )
        return "\n".join(lines)

    @staticmethod
    def _record_rejection_example(
        *,
        examples: list[dict[str, Any]],
        reason_counts: dict[str, int],
        chunk: EvidenceChunkRecord,
        document: DocumentRecord,
        matched_by: str,
        reasons: list[str],
    ) -> None:
        for reason in reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        if len(examples) >= 25:
            return
        examples.append(
            {
                "chunk_id": chunk.chunk_id,
                "document_id": document.document_id,
                "domain": document.domain,
                "source_family": document.source_family,
                "matched_by": matched_by,
                "reasons": reasons,
            }
        )

    def _write_retrieval_trace_event(
        self,
        *,
        event_id: str | None,
        run_id: str,
        task_id: str,
        query: str,
        source_families: list[str] | None,
        source_requirement: SourceRequirement | None,
        profile: RetrievalRankingProfile,
        candidate_limit: int,
        fts_raw_count: int,
        fts_eligible_count: int,
        fts_rejections: CandidateFilterTrace,
        dense_pool_count: int,
        dense_selected_count: int,
        dense_rejections: CandidateFilterTrace,
        merged_matches: list[dict[str, Any]],
        selected: list[ChunkRetrievalMatch],
        embedding_trace: EmbeddingScoreTrace,
        llm_rerank_trace: LLMRerankTrace,
        toc_trace: dict[str, Any] | None = None,
        section_context_trace: dict[str, Any] | None = None,
        parent_expansion_trace: dict[str, Any] | None = None,
        failure_reason: str | None,
    ) -> None:
        if not event_id:
            return
        toc_trace = toc_trace or {"applied": False}
        section_context_trace = section_context_trace or {"applied": False}
        parent_expansion_trace = parent_expansion_trace or {"applied": False}
        merged_trace = [
            {
                "chunk_id": match["chunk"].chunk_id,
                "document_id": match["document"].document_id,
                "matched_by": list(match.get("matched_by") or []),
                "bm25_raw": float(match.get("bm25_score") or 0.0),
            }
            for match in merged_matches[:50]
        ]
        selected_trace = [
            {
                "chunk_id": item.chunk.chunk_id,
                "document_id": item.document.document_id,
                "rank": item.rank,
                "final_score": item.final_score,
                "matched_by": item.matched_by,
                "title_entity": item.title_entity_score,
                "table_visual_intent_boost": item.intent_boost_score,
                "token_feature_score": item.token_feature_score,
                "token_feature_reasons": item.token_feature_reasons,
                "title_entity_gate_pass": item.title_entity_gate_pass,
                "title_entity_adjacent_promotion": item.title_entity_adjacent_promotion,
                "title_entity_gate_reasons": item.title_entity_gate_reasons,
                "bm25_gap_ratio_to_previous": item.bm25_gap_ratio_to_previous,
                "toc_matched": item.toc_matched,
                "toc_match_titles": item.toc_match_titles,
                "expanded_from_child_count": item.expanded_from_child_count,
                "expanded_from_child_ids": item.expanded_from_child_ids,
            }
            for item in selected
        ]
        self.store.write_retrieval_event(
            RetrievalEventRecord(
                event_id=event_id,
                run_id=run_id,
                task_id=task_id,
                query=query,
                provider="hybrid_chunk_retriever",
                source_family_requested=list(source_families or []),
                source_family_allowed=list(source_families or []),
                timestamp=datetime.now(UTC).isoformat(),
                num_candidates=fts_raw_count + dense_pool_count,
                num_fetched=len(merged_matches),
                num_documents_written=0,
                num_chunks_written=0,
                failure_reason=failure_reason,
                metadata={
                    "retrieval_trace": {
                        "ranking_profile": profile.value,
                        "candidate_limit": candidate_limit,
                        "fts": {
                            "raw_candidates": fts_raw_count,
                            "eligible_candidates": fts_eligible_count,
                            "rejected_candidates": fts_rejections.rejected_count,
                            "filter_reasons": fts_rejections.reasons,
                            "rejected_examples": fts_rejections.examples,
                        },
                        "dense": {
                            "pool_candidates": dense_pool_count,
                            "selected_candidates": dense_selected_count,
                            "rejected_candidates": dense_rejections.rejected_count,
                            "filter_reasons": dense_rejections.reasons,
                            "rejected_examples": dense_rejections.examples,
                        },
                        "merged_candidates": len(merged_matches),
                        "merged_examples": merged_trace,
                        "selected_chunks": selected_trace,
                        "embedding": {
                            "provider": embedding_trace.provider,
                            "model": embedding_trace.model,
                            "dimension": embedding_trace.dimension,
                            "is_mock": embedding_trace.is_mock,
                            "mode": embedding_trace.mode,
                            "fallback_used": embedding_trace.fallback_used,
                            "error": embedding_trace.error,
                            "cache_hit_count": embedding_trace.cache_hit_count,
                            "cache_miss_count": embedding_trace.cache_miss_count,
                        },
                        "llm_reranker": {
                            "applied": llm_rerank_trace.applied,
                            "model": llm_rerank_trace.model,
                            "top_n": llm_rerank_trace.top_n,
                            "excerpt_chars": llm_rerank_trace.excerpt_chars,
                            "raw_response": llm_rerank_trace.raw_response,
                            "latency_seconds": llm_rerank_trace.latency_seconds,
                            "error": llm_rerank_trace.error,
                        },
                        "toc_enhance": toc_trace,
                        "section_context_expansion": section_context_trace,
                        "parent_expansion": parent_expansion_trace,
                        "source_requirement": source_requirement.model_dump()
                        if source_requirement
                        else None,
                    }
                },
            )
        )


def _create_safe_fallback_embedding_provider(configurable: Configuration):
    try:
        return create_fallback_embedding_provider(configurable)
    except Exception:
        return MockEmbeddingProvider()


def _run_async_sync(coro, *, timeout: float | None = None):
    """Run an async embedding call from the retriever's synchronous API."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        if timeout is None:
            return asyncio.run(coro)
        return asyncio.run(asyncio.wait_for(coro, timeout=timeout))

    result: dict[str, Any] = {}

    def _runner() -> None:
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            result["value"] = loop.run_until_complete(coro)
        except BaseException as exc:  # pragma: no cover - re-raised in caller thread.
            result["error"] = exc
        finally:
            loop.close()
            asyncio.set_event_loop(None)

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join(timeout=timeout)
    if thread.is_alive():
        raise EmbeddingProviderTimeoutError(
            f"Embedding request exceeded local timeout: {timeout}s"
        )
    if "error" in result:
        raise result["error"]
    return result["value"]
