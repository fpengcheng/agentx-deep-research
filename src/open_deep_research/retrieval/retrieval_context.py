"""Structured retrieval context contract for LLM prompting and citation wiring."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime


@dataclass
class ScoreDetail:
    """Per-chunk score details suitable for tracing and debugging."""

    chunk_id: str
    total_score: float
    vector_score: float | None = None
    term_score: float | None = None
    rerank_score: float | None = None
    source_bonus: float = 0.0
    position_bonus: float = 0.0

    def to_dict(self) -> dict:
        payload = {
            "chunk_id": self.chunk_id,
            "total": round(self.total_score, 4),
        }
        if self.vector_score is not None:
            payload["vector"] = round(self.vector_score, 4)
        if self.term_score is not None:
            payload["term"] = round(self.term_score, 4)
        if self.rerank_score is not None:
            payload["rerank"] = round(self.rerank_score, 4)
        if self.source_bonus:
            payload["source_bonus"] = round(self.source_bonus, 4)
        if self.position_bonus:
            payload["position_bonus"] = round(self.position_bonus, 4)
        return payload


@dataclass
class RetrievedChunk:
    """Normalized chunk payload used by prompting, citations, and traces."""

    chunk_id: str
    content: str
    document_id: str
    document_name: str
    chunk_type: str = "text"
    similarity: float = 0.0
    vector_similarity: float | None = None
    term_similarity: float | None = None
    page_num: int | None = None
    positions: list[list] | None = None
    section_path: list[str] = field(default_factory=list)
    source_url: str | None = None
    image_ref: str | None = None
    mom_id: str | None = None
    mom_content: str | None = None
    metadata: dict = field(default_factory=dict)

    @property
    def section_title(self) -> str | None:
        if self.section_path:
            return self.section_path[-1]
        return self.metadata.get("section_title")


@dataclass
class DocAggregation:
    """Document-level aggregation over the retrieved chunks."""

    document_name: str
    document_id: str
    chunk_count: int
    total_score: float = 0.0


@dataclass
class RetrievalContext:
    """Normalized retrieval output ready for prompting and downstream renderers."""

    query: str
    prompt_context: str
    references: list[RetrievedChunk] = field(default_factory=list)
    doc_aggs: list[DocAggregation] = field(default_factory=list)
    scores: list[ScoreDetail] = field(default_factory=list)
    retrieval_trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    retrieval_params: dict = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    total_candidates: int = 0
    filtered_count: int = 0

    @property
    def chunk_count(self) -> int:
        return len(self.references)

    @property
    def has_results(self) -> bool:
        return self.chunk_count > 0

    @property
    def top_documents(self) -> list[DocAggregation]:
        return sorted(self.doc_aggs, key=lambda item: item.total_score, reverse=True)[:5]

    def to_trace_dict(self) -> dict:
        return {
            "trace_id": self.retrieval_trace_id,
            "query": self.query,
            "timestamp": self.created_at,
            "params": dict(self.retrieval_params),
            "result": {
                "total_candidates": self.total_candidates,
                "filtered_count": self.filtered_count,
                "returned_count": self.chunk_count,
                "top_documents": [
                    {
                        "name": document.document_name,
                        "document_id": document.document_id,
                        "count": document.chunk_count,
                        "total_score": round(document.total_score, 4),
                    }
                    for document in self.top_documents
                ],
            },
            "scores": [score.to_dict() for score in self.scores],
        }

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["has_results"] = self.has_results
        payload["chunk_count"] = self.chunk_count
        return payload
