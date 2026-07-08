from __future__ import annotations

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.application.citation_service import CitationService
from open_deep_research_app.qa.domain.enums import QAMode, QARunStatus
from open_deep_research_app.qa.domain.errors import CITATION_INVALID
from open_deep_research_app.qa.domain.models import (
    EvidencePack,
    EvidencePackItem,
    MessageCitationRecord,
    QARunRecord,
    RetrievalItem,
    RetrievalScore,
    RetrievalTestResult,
    RetrievalTrace,
    SourceScope,
)


def test_qa_domain_models_round_trip():
    score = RetrievalScore(bm25=0.7, dense=0.8, final=0.81)
    item = EvidencePackItem(
        chunk_id="chunk-1",
        document_id="doc-1",
        workspace_source_id="source-1",
        source_title="Doc",
        text="example",
        score=score,
        citation_safe=True,
        token_count=10,
    )
    trace = RetrievalTrace(query="q", profile="hybrid_rrf", selected_count=1)
    pack = EvidencePack(
        qa_run_id="qa-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        original_query="q",
        retrieval_query="q",
        source_scope=SourceScope(
            workspace_source_ids=["source-1"],
            document_ids=["doc-1"],
            use_all_ready_sources=False,
        ),
        selected_chunks=[item],
        retrieval_profile="hybrid_rrf",
        retrieval_trace=trace,
        total_evidence_tokens=10,
    )
    qa_run = QARunRecord(
        qa_run_id="qa-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        user_message_id="msg-user",
        status=QARunStatus.PENDING,
        original_query="q",
        retrieval_profile="hybrid_rrf",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    citation = MessageCitationRecord(
        citation_id="cit-1",
        assistant_message_id="msg-assistant",
        citation_index=1,
        chunk_id="chunk-1",
        document_id="doc-1",
        workspace_source_id="source-1",
        text_snapshot="example",
        created_at="2026-01-01T00:00:00Z",
    )
    retrieval_item = RetrievalItem(
        chunk_id="chunk-1",
        document_id="doc-1",
        workspace_source_id="source-1",
        text="example",
        score=score,
        retrieval_channels=["bm25", "dense"],
        citation_safe=True,
    )
    result = RetrievalTestResult(
        query="q",
        resolved_query="q",
        profile="hybrid_rrf",
        results=[retrieval_item],
        trace=trace,
    )

    assert pack.selected_chunks[0].chunk_id == "chunk-1"
    assert qa_run.status == QARunStatus.PENDING
    assert citation.citation_index == 1
    assert result.trace.profile == "hybrid_rrf"
    assert QAMode.WORKSPACE_QA.value == "workspace_qa"


def test_citation_service_requires_markers_when_evidence_exists():
    service = CitationService()
    pack = EvidencePack(
        qa_run_id="qa-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        original_query="q",
        retrieval_query="q",
        source_scope=SourceScope(),
        selected_chunks=[
            EvidencePackItem(
                chunk_id="chunk-1",
                document_id="doc-1",
                workspace_source_id="source-1",
                source_title="Doc",
                text="example",
                citation_safe=True,
                token_count=10,
            )
        ],
        retrieval_profile="hybrid_rrf",
        retrieval_trace=RetrievalTrace(query="q", profile="hybrid_rrf", selected_count=1),
    )

    with pytest.raises(AppError) as exc_info:
        service.validate_and_render(
            answer_markdown="没有引用的回答",
            evidence_pack=pack,
            assistant_message_id="msg-assistant",
            created_at="2026-01-01T00:00:00Z",
        )

    assert exc_info.value.code == CITATION_INVALID


def test_citation_service_repair_once_builds_cited_answer():
    service = CitationService()
    pack = EvidencePack(
        qa_run_id="qa-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        original_query="q",
        retrieval_query="q",
        source_scope=SourceScope(),
        selected_chunks=[
            EvidencePackItem(
                chunk_id="chunk-1",
                document_id="doc-1",
                workspace_source_id="source-1",
                source_title="Doc",
                text="example evidence text",
                citation_safe=True,
                token_count=10,
            )
        ],
        retrieval_profile="hybrid_rrf",
        retrieval_trace=RetrievalTrace(query="q", profile="hybrid_rrf", selected_count=1),
    )

    repaired = service.repair_once(evidence_pack=pack)

    assert repaired.insufficient_evidence is False
    assert "[[cite:chunk-1]]" in repaired.answer_markdown
