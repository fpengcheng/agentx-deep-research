"""Structured evidence models used by the DAG evidence memory runtime."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SearchResult:
    """Normalized search result returned by a provider."""

    title: str
    url: str
    snippet: str
    provider: str
    score: float = 0.0
    raw: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievalResult:
    """Provider-router result for a single DAG task retrieval attempt."""

    task_id: str
    query: str
    provider: str
    retrieval_status: str
    fallback_used: bool
    source_count: int
    effective_source_count: int
    search_errors: list[str] = field(default_factory=list)
    results: list[SearchResult] = field(default_factory=list)
    provider_query: str | None = None
    query_was_truncated: bool = False
    provider_attempts: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["results"] = [result.to_dict() for result in self.results]
        return payload


@dataclass
class EvidenceCandidate:
    """Chunked evidence candidate before persistence and compression."""

    task_id: str
    query: str
    source_url: str
    title: str
    chunk_text: str
    summary: str
    search_provider: str
    score: float = 0.0
    dedupe_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Evidence:
    """Persisted evidence row used by aggregation and writing."""

    task_id: str
    query: str
    source_url: str
    title: str
    chunk_text: str
    summary: str
    search_provider: str
    retrieval_status: str
    evidence_quality: str
    is_external_source: bool
    score: float
    evidence_quality_reason: str | None = None
    selected_stage: str = "raw"
    selected_for_writer: bool = False
    relevance_score: float | None = None
    mmr_score: float | None = None
    id: int | None = None
    embedding_path: str | None = None
    used_count: int = 0
    created_at: str | None = None
    metadata: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompressionResult:
    """Compression trace payload for one task."""

    task_id: str
    query: str
    raw_tokens: int
    compressed_tokens: int
    compression_ratio: float
    raw_chunks: int
    selected_chunks: int
    strategy: str
    embedding_mode: str
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int
    embedding_fallback_used: bool
    embedding_error: str | None = None
    selected_evidence_ids: list[int] = field(default_factory=list)
    selection_updates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
