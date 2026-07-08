"""Phase 3 retrieval test orchestration without LLM answer generation."""

from __future__ import annotations

from open_deep_research_app.qa.domain.enums import QAMode
from open_deep_research_app.qa.domain.models import RetrievalTestResult
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.domain.settings import WorkspaceQaPolicy


class RetrievalTestService:
    def __init__(self, *, context_ref_resolver, retrieval_adapter) -> None:
        self.context_ref_resolver = context_ref_resolver
        self.retrieval_adapter = retrieval_adapter

    def run(
        self,
        *,
        workspace_context: WorkspaceContext,
        conversation_id: str,
        query: str,
        workspace_source_ids: list[str] | None,
        context_refs: list[dict] | None,
        profile: str | None,
        top_k: int | None,
        rerank: bool | None,
        qa_settings: WorkspaceQaPolicy,
    ) -> RetrievalTestResult:
        if QAMode.WORKSPACE_QA.value != "workspace_qa":
            raise RuntimeError("Unexpected QA mode baseline.")
        del conversation_id, context_refs
        source_scope = self.context_ref_resolver.resolve_source_scope_only(
            workspace_id=workspace_context.workspace_id,
            explicit_workspace_source_ids=workspace_source_ids or [],
        )
        retrieval = self.retrieval_adapter.retrieve(
            workspace_context=workspace_context,
            query=query,
            source_scope=source_scope,
            settings=qa_settings,
            profile_override=profile,
            top_k=top_k,
            rerank_override=rerank,
        )
        return RetrievalTestResult(
            query=query,
            resolved_query=query,
            profile=retrieval["profile"],
            results=retrieval["results"],
            trace=retrieval["trace"],
        )
