from __future__ import annotations

from types import SimpleNamespace

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.application.context_assembler import (
    ContextAssembler,
)
from open_deep_research_app.qa.application.evidence_pack_builder import (
    EvidencePackBuilder,
)
from open_deep_research_app.qa.domain.models import SourceScope
from open_deep_research_app.qa.infrastructure.llm_gateway import WorkspaceQALLMGateway
from open_deep_research_app.qa.infrastructure.retrieval_router import (
    QARetrievalAdapterRouter,
)
from open_deep_research_app.report_review.application.followup_context_service import (
    FollowupContextService,
)
from open_deep_research_app.report_review.domain.errors import FOLLOWUP_SCOPE_INVALID
from open_deep_research_app.report_review.domain.models import CompositeEvidenceEntry


class _WorkspaceAdapter:
    def __init__(self) -> None:
        self.called = False

    def retrieve(self, **kwargs):
        self.called = True
        return {"profile": "workspace", "results": [], "trace": None}

    def _build_store(self, workspace_context):
        return None


class _RunScopedAdapter:
    def __init__(self, entries: list[CompositeEvidenceEntry]) -> None:
        self.entries = entries

    def retrieve_by_report_version(self, *, report_version_id: str, query: str, top_k: int):
        return self.entries[:top_k]


class _ParentContextExpander:
    def expand(self, *, store, chunk_id: str) -> str:
        return ""


class _UnusedRepo:
    def __getattr__(self, name):
        raise AssertionError(f"Repository should not be used: {name}")


def _settings():
    return SimpleNamespace(
        max_chunks_per_source=5,
        max_chunks_per_document=5,
        evidence_max_chunks=5,
        evidence_token_budget=1000,
    )


def test_strict_report_router_outputs_qa_retrieval_items():
    workspace = _WorkspaceAdapter()
    router = QARetrievalAdapterRouter(
        workspace_adapter=workspace,
        run_scoped_adapter=_RunScopedAdapter(
            [
                CompositeEvidenceEntry(
                    evidence_id="ev-1",
                    source_run_id="run-1",
                    attempt_id="attempt-1",
                    chunk_id="chunk-1",
                    document_id="doc-1",
                    text_snapshot="Report evidence explains citation support.",
                    score=0.91,
                )
            ]
        ),
    )

    result = router.retrieve(
        workspace_context=SimpleNamespace(workspace_id="workspace-1"),
        query="citation support",
        source_scope=SourceScope(),
        settings=_settings(),
        retrieval_scope_mode="strict_report",
        report_version_id="report-1",
        top_k=5,
    )

    assert not workspace.called
    assert result["profile"] == "report_scoped"
    assert result["results"][0].citation_safe is True
    assert result["results"][0].text == "Report evidence explains citation support."

    pack = EvidencePackBuilder(
        parent_context_expander=_ParentContextExpander(),
    ).build(
        qa_run_id="qa-1",
        workspace_id="workspace-1",
        conversation_id="conversation-1",
        original_query="citation support",
        retrieval_query="citation support",
        source_scope=SourceScope(),
        retrieval_result=result,
        settings=_settings(),
        store=None,
    )
    assert pack.retrieval_profile == "report_scoped"
    assert pack.selected_chunks[0].chunk_id == "chunk-1"


def test_strict_report_empty_result_does_not_fallback_to_workspace():
    workspace = _WorkspaceAdapter()
    router = QARetrievalAdapterRouter(
        workspace_adapter=workspace,
        run_scoped_adapter=_RunScopedAdapter([]),
    )

    result = router.retrieve(
        workspace_context=SimpleNamespace(workspace_id="workspace-1"),
        query="missing",
        source_scope=SourceScope(),
        settings=_settings(),
        retrieval_scope_mode="strict_report",
        report_version_id="report-1",
    )

    assert not workspace.called
    assert result["profile"] == "report_scoped_empty"
    assert result["results"] == []


def test_strict_report_missing_adapter_does_not_fallback_to_workspace():
    workspace = _WorkspaceAdapter()
    router = QARetrievalAdapterRouter(workspace_adapter=workspace)

    result = router.retrieve(
        workspace_context=SimpleNamespace(workspace_id="workspace-1"),
        query="missing",
        source_scope=SourceScope(),
        settings=_settings(),
        retrieval_scope_mode="strict_report",
        report_version_id="report-1",
    )

    assert not workspace.called
    assert result["profile"] == "report_scoped_empty"
    assert result["results"] == []
    assert "STRICT_REPORT_RETRIEVER_UNAVAILABLE" in result["trace"].warnings


def test_strict_report_missing_report_version_does_not_fallback_to_workspace():
    workspace = _WorkspaceAdapter()
    router = QARetrievalAdapterRouter(
        workspace_adapter=workspace,
        run_scoped_adapter=_RunScopedAdapter([]),
    )

    result = router.retrieve(
        workspace_context=SimpleNamespace(workspace_id="workspace-1"),
        query="missing",
        source_scope=SourceScope(),
        settings=_settings(),
        retrieval_scope_mode="strict_report",
        report_version_id=None,
    )

    assert not workspace.called
    assert result["profile"] == "report_scoped_empty"
    assert result["results"] == []
    assert "STRICT_REPORT_VERSION_ID_MISSING" in result["trace"].warnings


@pytest.mark.asyncio
async def test_strict_report_empty_evidence_uses_report_insufficient_message():
    result = {
        "profile": "report_scoped_empty",
        "results": [],
        "trace": QARetrievalAdapterRouter(
            workspace_adapter=_WorkspaceAdapter()
        ).retrieve(
            workspace_context=SimpleNamespace(workspace_id="workspace-1"),
            query="missing",
            source_scope=SourceScope(),
            settings=_settings(),
            retrieval_scope_mode="strict_report",
            report_version_id="report-1",
        )["trace"],
    }
    pack = EvidencePackBuilder(
        parent_context_expander=_ParentContextExpander(),
    ).build(
        qa_run_id="qa-1",
        workspace_id="workspace-1",
        conversation_id="conversation-1",
        original_query="missing",
        retrieval_query="missing",
        source_scope=SourceScope(),
        retrieval_result=result,
        settings=_settings(),
        store=None,
    )
    assembly = ContextAssembler().assemble(
        question="missing",
        resolved_query=SimpleNamespace(retrieval_query="missing"),
        recent_history=[],
        explicit_messages=[],
        evidence_pack=pack,
        settings=SimpleNamespace(history_max_messages=5),
    )

    draft = await WorkspaceQALLMGateway().generate(
        context=assembly,
        settings=SimpleNamespace(model="default", max_answer_tokens=128),
    )

    assert draft.insufficient_evidence is True
    assert draft.answer_markdown == "当前报告证据不足以支持该结论。"


def test_strict_report_rejects_external_search_before_persisting_context():
    service = FollowupContextService(
        fu_repo=_UnusedRepo(),
        rv_repo=_UnusedRepo(),
    )

    with pytest.raises(AppError) as exc_info:
        service.create_followup_context(
            report_version_id="report-1",
            conversation_id="conversation-1",
            scope_checksum="checksum",
            scope_mode="strict_report",
            allow_external_search=True,
        )

    assert exc_info.value.code == FOLLOWUP_SCOPE_INVALID
    assert exc_info.value.status_code == 400
