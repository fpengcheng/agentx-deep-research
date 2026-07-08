"""Provider-facing candidate models for the full-text RAG pipeline."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field


class SearchResultCandidate(BaseModel):
    """Search result before document fetching and chunk-level ingestion."""

    title: str | None = None
    url: str
    snippet: str | None = None
    provider: str
    source_family_hint: str = "unknown"
    published_at: str | None = None
    raw_content: str | None = None
    metadata: dict = Field(default_factory=dict)


class CandidateSearchProvider(Protocol):
    """Async search provider that returns candidate documents."""

    name: str
    source_family: str

    async def search_candidates(
        self,
        query: str,
        *,
        max_results: int = 5,
        source_family: str | None = None,
        constraints: dict | None = None,
    ) -> list[SearchResultCandidate]:
        """Return candidate documents for later fetching and chunking."""
