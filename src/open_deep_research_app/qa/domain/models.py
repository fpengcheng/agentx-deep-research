"""Phase 3 QA domain models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from open_deep_research_app.qa.domain.enums import QARunStatus


class SourceScope(BaseModel):
    workspace_source_ids: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    use_all_ready_sources: bool = False


class ResolvedContext(BaseModel):
    workspace_id: str
    conversation_id: str
    source_scope: SourceScope
    explicit_message_ids: list[str] = Field(default_factory=list)
    history_message_ids: list[str] = Field(default_factory=list)
    attachment_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RetrievalScore(BaseModel):
    bm25: float | None = None
    dense: float | None = None
    fused: float | None = None
    rerank: float | None = None
    final: float | None = None


class RetrievalItem(BaseModel):
    chunk_id: str
    document_id: str
    workspace_source_id: str
    source_title: str | None = None
    source_type: str | None = None
    source_url: str | None = None
    storage_key: str | None = None
    page_num: int | None = None
    section_title: str | None = None
    text: str
    score: RetrievalScore = Field(default_factory=RetrievalScore)
    retrieval_channels: list[str] = Field(default_factory=list)
    parent_chunk_id: str | None = None
    chunk_level: str | None = None
    retrieval_role: str | None = None
    citation_safe: bool = False
    global_evidence_ref: str | None = None


class RetrievalTrace(BaseModel):
    query: str
    profile: str
    bm25_hits: int = 0
    dense_hits: int = 0
    fusion_candidates: int = 0
    rerank_enabled: bool = False
    rerank_candidates: int = 0
    selected_count: int = 0
    fallback_level: int = 0
    filtered_inactive_sources: int = 0
    filtered_inactive_documents: int = 0
    filtered_unsafe_chunks: int = 0
    latency_ms: int = 0
    warnings: list[str] = Field(default_factory=list)


class EvidencePackItem(BaseModel):
    chunk_id: str
    document_id: str
    workspace_source_id: str
    source_title: str | None = None
    source_type: str | None = None
    source_url: str | None = None
    storage_key: str | None = None
    page_num: int | None = None
    section_title: str | None = None
    text: str
    parent_chunk_id: str | None = None
    parent_context: str | None = None
    score: RetrievalScore = Field(default_factory=RetrievalScore)
    citation_safe: bool = False
    global_evidence_ref: str | None = None
    token_count: int


class EvidencePack(BaseModel):
    qa_run_id: str
    workspace_id: str
    conversation_id: str
    original_query: str
    retrieval_query: str
    source_scope: SourceScope
    selected_chunks: list[EvidencePackItem] = Field(default_factory=list)
    retrieval_profile: str
    retrieval_trace: RetrievalTrace
    total_evidence_tokens: int = 0
    warnings: list[str] = Field(default_factory=list)


class ResolvedQuery(BaseModel):
    original_query: str
    retrieval_query: str
    rewrite_used: bool = False
    warnings: list[str] = Field(default_factory=list)


class QAAnswerDraft(BaseModel):
    answer_markdown: str
    insufficient_evidence: bool = False


class QARunRecord(BaseModel):
    qa_run_id: str
    workspace_id: str
    conversation_id: str
    user_message_id: str
    assistant_message_id: str | None = None
    status: QARunStatus
    original_query: str
    retrieval_query: str | None = None
    source_scope_json: dict | None = None
    retrieval_profile: str
    evidence_pack_json: dict | None = None
    retrieval_trace_json: dict | None = None
    model_name: str | None = None
    token_usage_json: dict | None = None
    latency_ms: int | None = None
    insufficient_evidence: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    completed_at: str | None = None


class MessageCitationRecord(BaseModel):
    citation_id: str
    assistant_message_id: str
    citation_index: int
    chunk_id: str
    document_id: str
    workspace_source_id: str
    source_title: str | None = None
    source_type: str | None = None
    source_url: str | None = None
    page_num: int | None = None
    section_title: str | None = None
    text_snapshot: str
    parent_chunk_id: str | None = None
    global_evidence_ref: str | None = None
    created_at: str


class QAResult(BaseModel):
    qa_run_id: str
    status: QARunStatus
    assistant_message: dict | None = None
    citations: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False


class RetrievalTestResult(BaseModel):
    query: str
    resolved_query: str
    profile: str
    results: list[RetrievalItem] = Field(default_factory=list)
    trace: RetrievalTrace
