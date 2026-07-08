"""QA retrieval router — dispatches to workspace or report-scoped retrieval."""

from open_deep_research_app.qa.domain.models import (
    RetrievalItem,
    RetrievalScore,
    RetrievalTrace,
)


class QARetrievalAdapterRouter:
    def __init__(self, workspace_adapter, run_scoped_adapter=None):
        self._workspace = workspace_adapter
        self._run_scoped = run_scoped_adapter

    def retrieve(
        self,
        *,
        workspace_context,
        query,
        source_scope,
        settings,
        retrieval_scope_mode="workspace",
        report_version_id=None,
        **kwargs,
    ):
        if retrieval_scope_mode == "strict_report":
            warnings: list[str] = []
            if self._run_scoped is None:
                warnings.append("STRICT_REPORT_RETRIEVER_UNAVAILABLE")
            if not report_version_id:
                warnings.append("STRICT_REPORT_VERSION_ID_MISSING")

            if self._run_scoped is None or not report_version_id:
                return {
                    "profile": "report_scoped_empty",
                    "results": [],
                    "trace": RetrievalTrace(
                        query=query,
                        profile="report_scoped_empty",
                        selected_count=0,
                        warnings=warnings,
                    ),
                }

            try:
                result = self._run_scoped.retrieve_by_report_version(
                    report_version_id=report_version_id,
                    query=query,
                    top_k=kwargs.get("top_k", 10),
                )
                items = [
                    RetrievalItem(
                        chunk_id=entry.chunk_id,
                        document_id=entry.document_id,
                        workspace_source_id=entry.workspace_source_id or entry.source_run_id,
                        source_title="Report evidence",
                        source_type="report",
                        text=entry.text_snapshot,
                        score=RetrievalScore(final=entry.score),
                        retrieval_channels=["report_scoped"],
                        citation_safe=True,
                        global_evidence_ref=entry.global_evidence_ref,
                    )
                    for entry in result
                    if entry.text_snapshot
                ]
                if items:
                    return {
                        "profile": "report_scoped",
                        "results": items,
                        "trace": RetrievalTrace(
                            query=query,
                            profile="report_scoped",
                            selected_count=len(items),
                            fusion_candidates=len(result),
                        ),
                    }
            except Exception:
                warnings.append("STRICT_REPORT_RETRIEVAL_FAILED")

            return {
                "profile": "report_scoped_empty",
                "results": [],
                "trace": RetrievalTrace(
                    query=query,
                    profile="report_scoped_empty",
                    selected_count=0,
                    warnings=warnings,
                ),
            }

        return self._workspace.retrieve(
            workspace_context=workspace_context,
            query=query,
            source_scope=source_scope,
            settings=settings,
            **kwargs,
        )

    def _build_store(self, workspace_context):
        return self._workspace._build_store(workspace_context)
