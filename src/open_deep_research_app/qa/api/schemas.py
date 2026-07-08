"""Phase 3 QA API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from open_deep_research_app.qa.domain.models import RetrievalItem, RetrievalTrace


class RetrievalTestRequest(BaseModel):
    query: str = Field(min_length=1)
    workspace_source_ids: list[str] = Field(default_factory=list)
    profile: str = Field(default="fts_only")
    top_k: int = Field(default=20, ge=1, le=100)
    rerank: bool = False
    context_refs: list[dict] = Field(default_factory=list)


class RetrievalTestResponse(BaseModel):
    query: str
    resolved_query: str
    profile: str
    results: list[RetrievalItem]
    trace: RetrievalTrace


class EvidenceDetailResponse(BaseModel):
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
    citation_safe: bool


class QAResponseRequest(BaseModel):
    user_message_id: str
    mode: str = "workspace_qa"


class QAResponsePayload(BaseModel):
    qa_run_id: str
    status: str
    assistant_message: dict | None = None
    citations: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False
