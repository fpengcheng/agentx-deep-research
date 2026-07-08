"""Parent-context expansion for selected evidence chunks."""

from __future__ import annotations

from open_deep_research.evidence.evidence_store import EvidenceStore


class ParentContextExpander:
    def expand(self, *, store: EvidenceStore, chunk_id: str) -> str | None:
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            return None
        parent = store.get_parent_chunk(chunk)
        if parent is None:
            return None
        return parent.text
