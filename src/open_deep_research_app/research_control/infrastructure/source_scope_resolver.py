"""Resolves and freezes the Source Scope for a compiler run."""

from __future__ import annotations

from open_deep_research_app.research_control.domain.models import (
    SourceScopeItem,
    SourceScopeSnapshot,
)


class SourceScopeResolver:
    def __init__(self, workspace_source_repo=None):
        self._source_repo = workspace_source_repo

    def resolve_all_ready(
        self,
        workspace_id: str,
    ) -> SourceScopeSnapshot:
        if self._source_repo is None:
            return SourceScopeSnapshot(mode="all_ready", sources=[])

        sources = []
        rows = self._source_repo.list_for_workspace(workspace_id)
        for row in rows:
            r = dict(row) if not hasattr(row, "keys") else row
            if (
                r.get("business_status") == "active"
                and r.get("ingestion_status") == "ready"
                and r.get("document_id")
            ):
                sources.append(SourceScopeItem(
                    workspace_source_id=r["workspace_source_id"],
                    document_id=r["document_id"],
                    source_type=r.get("source_type", "unknown"),
                    source_title=r.get("title"),
                ))
        return SourceScopeSnapshot(mode="all_ready", sources=sources)

    def resolve_explicit(
        self,
        workspace_id: str,
        workspace_source_ids: list[str],
    ) -> SourceScopeSnapshot:
        if self._source_repo is None:
            return SourceScopeSnapshot(mode="explicit", sources=[])

        sources = []
        for ws_id in workspace_source_ids:
            row = self._source_repo.get_by_id(ws_id)
            if row is None:
                continue
            r = dict(row) if not hasattr(row, "keys") else row
            if r.get("workspace_id") != workspace_id:
                continue
            if (
                r.get("business_status") == "active"
                and r.get("ingestion_status") == "ready"
                and r.get("document_id")
            ):
                sources.append(SourceScopeItem(
                    workspace_source_id=r["workspace_source_id"],
                    document_id=r["document_id"],
                    source_type=r.get("source_type", "unknown"),
                    source_title=r.get("title"),
                ))
        return SourceScopeSnapshot(mode="explicit", sources=sources)
