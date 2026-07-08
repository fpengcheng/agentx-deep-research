"""Document-backed chunk evidence models for the full-text RAG pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SourceFamily = Literal[
    "web",
    "news",
    "academic_preprint",
    "peer_reviewed_journal",
    "official_doc",
    "company_doc",
    "code",
    "local",
    "local_file",
    "unknown",
]

SupportLabel = Literal[
    "supported",
    "partially_supported",
    "unsupported",
    "refuted",
    "source_constraint_violation",
    "needs_more_context",
]


class DocumentRecord(BaseModel):
    """One fetched and parsed source document."""

    document_id: str
    canonical_url: str | None = None
    original_url: str | None = None
    title: str | None = None
    domain: str | None = None
    source_family: SourceFamily = "unknown"
    source_subtype: str | None = None
    publisher: str | None = None
    authors: list[str] = Field(default_factory=list)
    published_at: str | None = None
    fetched_at: str
    content_type: str | None = None
    content_hash: str
    parser_version: str
    raw_path: str | None = None
    clean_text_path: str | None = None
    credibility_score: float = 0.0
    freshness_score: float = 0.0
    source_constraint_score: float = 0.0
    citation_safe: bool = False
    source_quality_tier: str | None = None
    language: str | None = None
    classification_confidence: float = 0.0
    classification_reason: str | None = None
    metadata_warnings: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class EvidenceChunkRecord(BaseModel):
    """One chunk of text that can support a claim or task finding."""

    chunk_id: str
    document_id: str
    text: str
    section_title: str | None = None
    page_num: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    token_count: int
    chunk_hash: str
    created_at: str
    metadata: dict = Field(default_factory=dict)


class ChunkEmbeddingRecord(BaseModel):
    """Persisted embedding vector for one evidence chunk."""

    chunk_id: str
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int
    vector: list[float]
    created_at: str
    embedding_text_hash: str | None = None


class RetrievalEventRecord(BaseModel):
    """Trace row for one chunk-level retrieval and ingestion event."""

    event_id: str
    run_id: str
    task_id: str | None = None
    query: str
    provider: str
    source_family_requested: list[str] = Field(default_factory=list)
    source_family_allowed: list[str] = Field(default_factory=list)
    timestamp: str
    num_candidates: int = 0
    num_fetched: int = 0
    num_documents_written: int = 0
    num_chunks_written: int = 0
    failure_reason: str | None = None
    metadata: dict = Field(default_factory=dict)


class ChunkScoreRecord(BaseModel):
    """Scoring row for a chunk in a task/run retrieval context."""

    score_id: str
    run_id: str
    chunk_id: str
    event_id: str | None = None
    task_id: str | None = None
    relevance_score: float = 0.0
    bm25_score: float = 0.0
    bm25_raw: float | None = None
    bm25_norm: float | None = None
    embedding_score: float = 0.0
    embedding_provider: str | None = None
    embedding_is_mock: bool | None = None
    mmr_score: float = 0.0
    source_quality_score: float = 0.0
    freshness_score: float = 0.0
    support_potential_score: float = 0.0
    source_constraint_score: float = 0.0
    final_score: float = 0.0
    final_rank: int | None = None
    selected_stage: str | None = None
    selected_for_writer: bool = False
    rationale: str | None = None
    ranking_profile: str | None = None
    score_components: dict = Field(default_factory=dict)
    normalization_method: str | None = None


class ClaimRecord(BaseModel):
    """One claim generated or extracted for chunk-level support checking."""

    claim_id: str
    run_id: str
    report_id: str | None = None
    section_id: str | None = None
    claim_text: str
    claim_type: str = "other"
    risk_level: str = "medium"
    requires_citation: bool = True
    required_evidence_count: int = 1
    created_at: str
    metadata: dict = Field(default_factory=dict)


class ClaimSupportRecord(BaseModel):
    """Support judgement linking a claim to a specific evidence chunk."""

    claim_id: str
    chunk_id: str
    run_id: str
    support_label: SupportLabel
    support_score: float = 0.0
    rationale: str
    verifier_model: str
    verified_at: str
    binding_method: str | None = None
    evidence_context_window: str | None = None
    repair_round: int | None = None
    pre_repair_label: SupportLabel | None = None
    post_repair_label: SupportLabel | None = None
    metadata: dict = Field(default_factory=dict)
