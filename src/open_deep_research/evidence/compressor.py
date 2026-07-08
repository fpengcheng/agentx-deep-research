"""Evidence compression using similarity filtering and MMR reranking."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.document_models import (
    ChunkScoreRecord,
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.evidence.embedding import cosine_similarity
from open_deep_research.evidence.embeddings import (
    create_embedding_provider,
    create_fallback_embedding_provider,
    embed_with_fallback,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.evidence.mmr import mmr_select_with_scores
from open_deep_research.evidence.quality import (
    quality_for_l2_selection,
    quality_for_writer_selection,
)
from open_deep_research.evidence.schema import CompressionResult
from open_deep_research.evidence.source_gate import (
    explain_chunk_writer_eligibility,
    is_evidence_row_writer_eligible,
)
from open_deep_research.retrieval_text_fields import (
    embedding_text_for_chunk,
    fts_text_for_chunk,
)

if TYPE_CHECKING:
    from open_deep_research.retrieval.source_policy import SourceRequirement


def _tokenize(text: str) -> set[str]:
    """Lowercase token extraction for keyword scoring.

    Keeps CJK characters as unigrams and Latin words at >= 2 chars.
    """
    tokens: set[str] = set()
    for match in re.finditer(r"[一-鿿]", text or ""):
        tokens.add(match.group(0).lower())
    for match in re.finditer(r"[a-zA-Z0-9]{2,}", text or ""):
        tokens.add(match.group(0).lower())
    return tokens


def _keyword_score(query: str, chunk_text: str) -> float:
    """Jaccard-style keyword overlap score between query and chunk text."""
    query_tokens = _tokenize(query)
    if not query_tokens:
        return 0.0
    chunk_tokens = _tokenize(chunk_text)
    if not chunk_tokens:
        return 0.0
    intersection = len(query_tokens & chunk_tokens)
    return intersection / min(len(query_tokens), len(chunk_tokens))


def _fuse_scores(embedding_score: float, keyword_score: float, keyword_weight: float = 0.3) -> float:
    """Linear fusion of embedding relevance and keyword overlap."""
    return (1.0 - keyword_weight) * embedding_score + keyword_weight * keyword_score


@dataclass
class ChunkCompressionResult:
    """Trace payload for chunk-level writer evidence selection."""

    run_id: str
    task_id: str
    query: str
    raw_tokens: int
    compressed_tokens: int
    compression_ratio: float
    raw_chunks: int
    selected_chunks: int
    strategy: str
    selected_chunk_ids: list[str]
    independent_document_count: int
    unique_domain_count: int
    source_filtered_chunk_ids: list[str]
    domain_limited_chunk_ids: list[str]
    document_limited_chunk_ids: list[str]
    insufficient_independent_documents: bool
    selection_updates: list[dict[str, Any]]
    compression_funnel_trace: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def estimate_tokens(text: str) -> int:
    """Cheap token estimate for trace reporting."""

    return max(1, len(text or "") // 4)


async def compress_chunks(
    *,
    configurable: Configuration,
    run_id: str,
    task_id: str,
    query: str,
    chunks: list[EvidenceChunkRecord],
    chunk_scores: list[ChunkScoreRecord],
    source_requirement: SourceRequirement | None = None,
    documents_by_id: dict[str, DocumentRecord] | None = None,
    store: EvidenceStore | None = None,
    l1_top_k: int | None = None,
    l2_top_k: int | None = None,
    l3_top_k: int | None = None,
) -> tuple[list[EvidenceChunkRecord], ChunkCompressionResult]:
    """Select writer-ready full-text chunks with source gates, score ranking, and MMR."""

    l1_limit = l1_top_k or max(1, configurable.max_chunks_for_task_writer * 2)
    l2_limit = l2_top_k or max(1, configurable.max_chunks_for_task_writer)
    l3_limit = l3_top_k or max(1, configurable.max_chunks_for_task_writer)
    documents_by_id = documents_by_id or {}
    score_by_chunk_id = _best_score_by_chunk_id(chunk_scores)

    source_filtered_chunk_ids: list[str] = []
    source_gate_dropped: list[dict[str, Any]] = []
    eligible_chunks: list[EvidenceChunkRecord] = []
    for chunk in chunks:
        document = documents_by_id.get(chunk.document_id)
        gate_decision = explain_chunk_writer_eligibility(
            chunk=chunk,
            document=document,
            source_requirement=source_requirement,
        )
        if not gate_decision.eligible:
            source_filtered_chunk_ids.append(chunk.chunk_id)
            source_gate_dropped.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "reason": gate_decision.reason,
                    "source_family": gate_decision.source_family,
                    "source_constraint_score": gate_decision.source_constraint_score,
                }
            )
            continue
        eligible_chunks.append(chunk)

    if not eligible_chunks:
        empty_funnel_trace = _build_chunk_funnel_trace(
            task_id=task_id,
            query=query,
            retrieved_chunks=chunks,
            source_gate_dropped=source_gate_dropped,
            l1_chunks=[],
            l1_dropped=[],
            l2_chunks=[],
            mmr_dropped=[],
            selected_chunks=[],
            writer_dropped=[],
        )
        return [], ChunkCompressionResult(
            run_id=run_id,
            task_id=task_id,
            query=query,
            raw_tokens=sum(estimate_tokens(chunk.text) for chunk in chunks),
            compressed_tokens=0,
            compression_ratio=1.0 if chunks else 0.0,
            raw_chunks=len(chunks),
            selected_chunks=0,
            strategy="L0_source_gate + L1_keyword_embedding_score + L2_mmr + L3_writer_limits",
            selected_chunk_ids=[],
            independent_document_count=0,
            unique_domain_count=0,
            source_filtered_chunk_ids=source_filtered_chunk_ids,
            domain_limited_chunk_ids=[],
            document_limited_chunk_ids=[],
            insufficient_independent_documents=bool(chunks),
            selection_updates=[],
            compression_funnel_trace=empty_funnel_trace,
        )

    ranked_eligible = sorted(
        eligible_chunks,
        key=lambda chunk: _fuse_scores(
            embedding_score=_score_for_chunk(
                score_by_chunk_id.get(chunk.chunk_id)
            ),
            keyword_score=_keyword_score(query, fts_text_for_chunk(chunk)),
        ),
        reverse=True,
    )
    l1_chunks = ranked_eligible[: min(l1_limit, len(eligible_chunks))]
    l1_ids = {chunk.chunk_id for chunk in l1_chunks}
    l1_dropped = [
        {
            "chunk_id": chunk.chunk_id,
            "reason": "low_score",
            "final_score": _fuse_scores(
                embedding_score=_score_for_chunk(
                    score_by_chunk_id.get(chunk.chunk_id)
                ),
                keyword_score=_keyword_score(query, fts_text_for_chunk(chunk)),
            ),
        }
        for chunk in ranked_eligible
        if chunk.chunk_id not in l1_ids
    ]

    primary_provider = create_embedding_provider(configurable)
    fallback_provider = create_fallback_embedding_provider(configurable)
    vectors, _embedding_meta = await embed_with_fallback(
        texts=[query, *[embedding_text_for_chunk(chunk) for chunk in l1_chunks]],
        primary_provider=primary_provider,
        fallback_provider=fallback_provider,
    )
    query_embedding = vectors[0]
    chunk_embeddings = vectors[1:]
    must_keep_top_n = min(5, len(l1_chunks), max(0, l2_limit))
    must_keep = l1_chunks[:must_keep_top_n]
    mmr_candidate_chunks = l1_chunks[must_keep_top_n:]
    mmr_candidate_embeddings = chunk_embeddings[must_keep_top_n:]
    mmr_docs = [{"chunk": chunk} for chunk in mmr_candidate_chunks]
    mmr_rows = mmr_select_with_scores(
        query_embedding,
        mmr_candidate_embeddings,
        mmr_docs,
        top_k=max(0, min(l2_limit - len(must_keep), len(mmr_candidate_chunks))),
    )
    l2_chunks = [(chunk, 1.0) for chunk in must_keep] + [
        (row["chunk"], mmr_score)
        for row, mmr_score in mmr_rows
    ]
    l2_ids = {chunk.chunk_id for chunk, _mmr_score in l2_chunks}
    mmr_dropped = [
        {
            "chunk_id": chunk.chunk_id,
            "reason": "mmr_redundant",
        }
        for chunk in l1_chunks
        if chunk.chunk_id not in l2_ids
    ]

    selected_chunks: list[EvidenceChunkRecord] = []
    selection_updates: list[dict[str, Any]] = []
    document_counts: dict[str, int] = {}
    domain_counts: dict[str, int] = {}
    document_limited_chunk_ids: list[str] = []
    domain_limited_chunk_ids: list[str] = []
    for rank, (chunk, mmr_score) in enumerate(l2_chunks, start=1):
        if len(selected_chunks) >= l3_limit:
            break
        document = documents_by_id.get(chunk.document_id)
        domain = document.domain if document else None
        if document_counts.get(chunk.document_id, 0) >= configurable.max_chunks_per_document:
            document_limited_chunk_ids.append(chunk.chunk_id)
            continue
        if domain and domain_counts.get(domain, 0) >= configurable.max_chunks_per_domain:
            domain_limited_chunk_ids.append(chunk.chunk_id)
            continue

        selected_chunks.append(chunk)
        document_counts[chunk.document_id] = document_counts.get(chunk.document_id, 0) + 1
        if domain:
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
        score = score_by_chunk_id.get(chunk.chunk_id)
        selection_updates.append(
            {
                "chunk_id": chunk.chunk_id,
                "selected_stage": "writer",
                "selected_for_writer": True,
                "final_rank": rank,
                "final_score": _score_for_chunk(score),
                "mmr_score": round(mmr_score, 6),
            }
        )

    if store is not None:
        store.mark_chunks_selected_for_writer(
            run_id=run_id,
            task_id=task_id,
            chunk_ids=[chunk.chunk_id for chunk in selected_chunks],
            stage="writer",
        )

    independent_document_count = len({chunk.document_id for chunk in selected_chunks})
    high_risk_minimum = max(1, configurable.min_independent_documents_for_high_risk)
    insufficient_independent_documents = (
        len(selected_chunks) > 0
        and independent_document_count < high_risk_minimum
        and len({chunk.document_id for chunk in eligible_chunks}) >= high_risk_minimum
    )
    raw_tokens = sum(estimate_tokens(chunk.text) for chunk in chunks)
    compressed_tokens = sum(estimate_tokens(chunk.text) for chunk in selected_chunks)
    compression_ratio = 1 - compressed_tokens / max(raw_tokens, 1)
    selected_ids = {chunk.chunk_id for chunk in selected_chunks}
    writer_dropped = [
        {
            "chunk_id": chunk.chunk_id,
            "reason": (
                "document_limit"
                if chunk.chunk_id in document_limited_chunk_ids
                else "domain_limit"
                if chunk.chunk_id in domain_limited_chunk_ids
                else "writer_budget"
            ),
        }
        for chunk, _mmr_score in l2_chunks
        if chunk.chunk_id not in selected_ids
    ]
    compression_funnel_trace = _build_chunk_funnel_trace(
        task_id=task_id,
        query=query,
        retrieved_chunks=chunks,
        source_gate_dropped=source_gate_dropped,
        l1_chunks=l1_chunks,
        l1_dropped=l1_dropped,
        l2_chunks=[chunk for chunk, _mmr_score in l2_chunks],
        mmr_dropped=mmr_dropped,
        selected_chunks=selected_chunks,
        writer_dropped=writer_dropped,
    )
    return selected_chunks, ChunkCompressionResult(
        run_id=run_id,
        task_id=task_id,
        query=query,
        raw_tokens=raw_tokens,
        compressed_tokens=compressed_tokens,
        compression_ratio=round(compression_ratio, 3),
        raw_chunks=len(chunks),
        selected_chunks=len(selected_chunks),
        strategy="L0_source_gate + L1_chunk_score + L2_mmr + L3_writer_limits",
        selected_chunk_ids=[chunk.chunk_id for chunk in selected_chunks],
        independent_document_count=independent_document_count,
        unique_domain_count=len(domain_counts),
        source_filtered_chunk_ids=source_filtered_chunk_ids,
        domain_limited_chunk_ids=domain_limited_chunk_ids,
        document_limited_chunk_ids=document_limited_chunk_ids,
        insufficient_independent_documents=insufficient_independent_documents,
        selection_updates=selection_updates,
        compression_funnel_trace=compression_funnel_trace,
    )


def _build_chunk_funnel_trace(
    *,
    task_id: str,
    query: str,
    retrieved_chunks: list[EvidenceChunkRecord],
    source_gate_dropped: list[dict[str, Any]],
    l1_chunks: list[EvidenceChunkRecord],
    l1_dropped: list[dict[str, Any]],
    l2_chunks: list[EvidenceChunkRecord],
    mmr_dropped: list[dict[str, Any]],
    selected_chunks: list[EvidenceChunkRecord],
    writer_dropped: list[dict[str, Any]],
) -> dict[str, Any]:
    eligible_ids = {
        chunk.chunk_id
        for chunk in retrieved_chunks
    } - {
        item["chunk_id"]
        for item in source_gate_dropped
    }
    return {
        "task_id": task_id,
        "query": query,
        "retrieved": {
            "count": len(retrieved_chunks),
            "chunk_ids": [chunk.chunk_id for chunk in retrieved_chunks],
        },
        "after_source_gate": {
            "count": len(eligible_ids),
            "chunk_ids": list(eligible_ids),
            "dropped": source_gate_dropped,
        },
        "after_l1_score": {
            "count": len(l1_chunks),
            "chunk_ids": [chunk.chunk_id for chunk in l1_chunks],
            "dropped": l1_dropped,
        },
        "after_mmr": {
            "count": len(l2_chunks),
            "chunk_ids": [chunk.chunk_id for chunk in l2_chunks],
            "dropped": mmr_dropped,
        },
        "after_writer_limits": {
            "count": len(selected_chunks),
            "chunk_ids": [chunk.chunk_id for chunk in selected_chunks],
            "dropped": writer_dropped,
        },
    }


def _best_score_by_chunk_id(
    scores: list[ChunkScoreRecord],
) -> dict[str, ChunkScoreRecord]:
    best: dict[str, ChunkScoreRecord] = {}
    for score in scores:
        current = best.get(score.chunk_id)
        if current is None or _score_for_chunk(score) > _score_for_chunk(current):
            best[score.chunk_id] = score
    return best


def _score_for_chunk(score: ChunkScoreRecord | None) -> float:
    if score is None:
        return 0.0
    return max(
        score.final_score,
        score.relevance_score,
        score.embedding_score,
        score.bm25_score,
    )


def _document_matches_source_requirement(
    document: DocumentRecord,
    source_requirement: SourceRequirement | None,
) -> bool:
    if source_requirement is None:
        return True
    from open_deep_research.retrieval.source_policy import (
        document_matches_source_requirement,
    )

    return document_matches_source_requirement(document, source_requirement)


async def compress_evidence(
    *,
    configurable: Configuration,
    task_id: str,
    query: str,
    retrieval_status: str,
    evidence_rows: list[dict[str, Any]],
    l1_top_k: int = 30,
    l2_top_k: int = 10,
    l3_top_k: int = 5,
) -> tuple[list[dict[str, Any]], CompressionResult]:
    """Select evidence through L1 similarity, L2 MMR, and L3 original preservation."""

    if not evidence_rows:
        return [], CompressionResult(
            task_id=task_id,
            query=query,
            raw_tokens=0,
            compressed_tokens=0,
            compression_ratio=0.0,
            raw_chunks=0,
            selected_chunks=0,
            strategy=f"L1_keyword_embedding_top{l1_top_k} + L2_mmr_top{l2_top_k} + L3_original_top{l3_top_k}",
            embedding_mode="mock" if configurable.embedding_provider == "mock" else "real",
            embedding_provider=configurable.embedding_provider,
            embedding_model=configurable.embedding_model,
            embedding_dimension=0,
            embedding_fallback_used=False,
            embedding_error=None,
            selected_evidence_ids=[],
            selection_updates=[],
        )

    evidence_rows = [row for row in evidence_rows if is_evidence_row_writer_eligible(row)]
    if not evidence_rows:
        return [], CompressionResult(
            task_id=task_id,
            query=query,
            raw_tokens=0,
            compressed_tokens=0,
            compression_ratio=0.0,
            raw_chunks=0,
            selected_chunks=0,
            strategy=f"L0_source_gate + L1_embedding_top{l1_top_k} + L2_mmr_top{l2_top_k} + L3_original_top{l3_top_k}",
            embedding_mode="mock" if configurable.embedding_provider == "mock" else "real",
            embedding_provider=configurable.embedding_provider,
            embedding_model=configurable.embedding_model,
            embedding_dimension=0,
            embedding_fallback_used=False,
            embedding_error=None,
            selected_evidence_ids=[],
            selection_updates=[],
        )

    docs = [row.get("chunk_text", "") for row in evidence_rows]
    primary_provider = create_embedding_provider(configurable)
    fallback_provider = create_fallback_embedding_provider(configurable)
    vectors, embedding_meta = await embed_with_fallback(
        texts=[query, *docs],
        primary_provider=primary_provider,
        fallback_provider=fallback_provider,
    )
    query_embedding = vectors[0]
    doc_embeddings = vectors[1:]

    ranked = [
        (
            index,
            _fuse_scores(
                embedding_score=cosine_similarity(query_embedding, embedding),
                keyword_score=_keyword_score(query, docs[index]),
            ),
        )
        for index, embedding in enumerate(doc_embeddings)
    ]
    ranked.sort(key=lambda item: item[1], reverse=True)
    ranked = ranked[: min(l1_top_k, len(docs))]
    l1_rows = []
    selection_updates: list[dict[str, Any]] = []
    for index, score in ranked:
        row = dict(evidence_rows[index])
        row["relevance_score"] = round(score, 6)
        row["selected_stage"] = "L1"
        l1_rows.append(row)
        if row.get("id") is not None:
            selection_updates.append(
                {
                    "evidence_id": int(row["id"]),
                    "evidence_quality": "medium",
                    "evidence_quality_reason": "Selected by L1 similarity.",
                    "selected_stage": "L1",
                    "selected_for_writer": False,
                    "relevance_score": round(score, 6),
                    "mmr_score": None,
                }
            )
    l1_embeddings = [doc_embeddings[index] for index, _score in ranked]
    mmr_ranked_rows = mmr_select_with_scores(
        query_embedding,
        l1_embeddings,
        l1_rows,
        top_k=min(l2_top_k, len(l1_rows)),
    )
    l2_rows: list[dict[str, Any]] = []
    l2_selection_quality = quality_for_l2_selection(retrieval_status)
    writer_selection_quality = quality_for_writer_selection(retrieval_status)
    for row, mmr_score in mmr_ranked_rows:
        selected_row = dict(row)
        selected_row["mmr_score"] = round(mmr_score, 6)
        selected_row["selected_stage"] = "L2_MMR"
        l2_rows.append(selected_row)
        if selected_row.get("id") is not None:
            selection_updates.append(
                {
                    "evidence_id": int(selected_row["id"]),
                    "evidence_quality": l2_selection_quality,
                    "evidence_quality_reason": "Selected by MMR for relevance and diversity.",
                    "selected_stage": "L2_MMR",
                    "selected_for_writer": False,
                    "relevance_score": selected_row.get("relevance_score"),
                    "mmr_score": round(mmr_score, 6),
                }
            )

    selected_rows = []
    for row in l2_rows[: min(l3_top_k, len(l2_rows))]:
        writer_row = dict(row)
        writer_row["selected_stage"] = "writer"
        writer_row["selected_for_writer"] = True
        selected_rows.append(writer_row)
        if writer_row.get("id") is not None:
            selection_updates.append(
                {
                    "evidence_id": int(writer_row["id"]),
                    "evidence_quality": writer_selection_quality,
                    "evidence_quality_reason": "Included in final writer evidence context.",
                    "selected_stage": "writer",
                    "selected_for_writer": True,
                    "relevance_score": writer_row.get("relevance_score"),
                    "mmr_score": writer_row.get("mmr_score"),
                }
            )

    raw_tokens = sum(estimate_tokens(row.get("chunk_text", "")) for row in evidence_rows)
    compressed_tokens = sum(
        estimate_tokens(row.get("chunk_text", "")) for row in selected_rows
    )
    compression_ratio = 1 - compressed_tokens / max(raw_tokens, 1)

    return selected_rows, CompressionResult(
        task_id=task_id,
        query=query,
        raw_tokens=raw_tokens,
        compressed_tokens=compressed_tokens,
        compression_ratio=round(compression_ratio, 3),
        raw_chunks=len(evidence_rows),
        selected_chunks=len(selected_rows),
        strategy=f"L1_embedding_top{l1_top_k} + L2_mmr_top{l2_top_k} + L3_original_top{l3_top_k}",
        embedding_mode=embedding_meta["embedding_mode"],
        embedding_provider=embedding_meta["embedding_provider"],
        embedding_model=embedding_meta["embedding_model"],
        embedding_dimension=embedding_meta["embedding_dimension"],
        embedding_fallback_used=embedding_meta["embedding_fallback_used"],
        embedding_error=embedding_meta["embedding_error"],
        selected_evidence_ids=[
            int(row["id"]) for row in selected_rows if row.get("id") is not None
        ],
        selection_updates=selection_updates,
    )
