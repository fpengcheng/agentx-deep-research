"""Search provider implementations for evidence retrieval."""

from __future__ import annotations

from abc import ABC, abstractmethod

from langchain_core.runnables import RunnableConfig

from open_deep_research.evidence.schema import SearchResult
from open_deep_research.utils import get_serper_api_key, get_tavily_api_key


class SearchProvider(ABC):
    """Abstract async search provider interface."""

    name: str

    @abstractmethod
    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        """Return normalized search results for one query."""


class LocalMockSearchProvider(SearchProvider):
    """Deterministic provider for tests and fallback workflows."""

    name = "local_mock"

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        trimmed_query = " ".join(query.split())[:120] or "untitled topic"
        results = [
            SearchResult(
                title=f"Mock industry overview for {trimmed_query}",
                url="https://mock.local/evidence/overview",
                snippet=(
                    f"Mock evidence for {trimmed_query}. Teams report repeated usage in code review, "
                    "documentation, and regression triage workflows."
                ),
                provider=self.name,
                score=0.91,
            ),
            SearchResult(
                title=f"Mock adoption signals for {trimmed_query}",
                url="https://mock.local/evidence/adoption",
                snippet=(
                    f"Additional mock evidence for {trimmed_query}. Adoption remains strongest when "
                    "human review and clear task boundaries are present."
                ),
                provider=self.name,
                score=0.82,
            ),
            SearchResult(
                title=f"Mock risk notes for {trimmed_query}",
                url="https://mock.local/evidence/risks",
                snippet=(
                    f"Mock risk summary for {trimmed_query}. The most cited issues are retrieval quality, "
                    "hallucinations, and unreliable benchmark comparisons."
                ),
                provider=self.name,
                score=0.76,
            ),
        ]
        return results[:max_results]


class DuckDuckGoSearchProvider(SearchProvider):
    """DuckDuckGo provider — delegates to unified search layer."""

    name = "duckduckgo"

    def __init__(self, config: RunnableConfig | None = None) -> None:
        self.config = config

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        from open_deep_research.search.providers.duckduckgo import (
            DuckDuckGoSearchProvider as NewDDGProvider,
        )
        from open_deep_research.search.schema import SearchRequest as NewSearchRequest

        provider = NewDDGProvider()
        unified_results = await provider.search(
            NewSearchRequest(query=query, max_results=max_results, include_raw=True)
        )
        normalized: list[SearchResult] = []
        for item in unified_results:
            normalized.append(
                SearchResult(
                    title=item.title,
                    url=item.url,
                    snippet=item.snippet or "",
                    provider=self.name,
                    raw=item.raw or {},
                )
            )
        return normalized


class TavilySearchProvider(SearchProvider):
    """Tavily provider — delegates to unified search layer."""

    name = "tavily"

    def __init__(self, config: RunnableConfig | None = None) -> None:
        self.config = config

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        from open_deep_research.search.providers.tavily import (
            TavilySearchProvider as NewTavilyProvider,
        )
        from open_deep_research.search.schema import SearchRequest as NewSearchRequest

        provider = NewTavilyProvider(
            api_key=get_tavily_api_key(self.config) or None,
        )
        unified_results = await provider.search(
            NewSearchRequest(query=query, max_results=max_results, include_raw=True)
        )
        normalized: list[SearchResult] = []
        for item in unified_results:
            normalized.append(
                SearchResult(
                    title=item.title,
                    url=item.url,
                    snippet=item.snippet or "",
                    provider=self.name,
                    score=item.score or 0.0,
                    raw=item.raw or {},
                )
            )
        return normalized


class SerperSearchProvider(SearchProvider):
    """Serper (Google Search) provider — delegates to the unified search layer."""

    name = "serper"

    def __init__(self, config: RunnableConfig | None = None) -> None:
        self.config = config

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        from open_deep_research.search.providers.serper import (
            SerperSearchProvider as NewSerperProvider,
        )
        from open_deep_research.search.schema import SearchRequest as NewSearchRequest

        provider = NewSerperProvider(
            api_key=await get_serper_api_key(self.config) or None,
        )
        unified_results = await provider.search(
            NewSearchRequest(query=query, max_results=max_results, include_raw=True)
        )
        # Map to evidence-level SearchResult (compatible with existing ProviderRouter)
        normalized: list[SearchResult] = []
        for item in unified_results:
            normalized.append(
                SearchResult(
                    title=item.title,
                    url=item.url,
                    snippet=item.snippet or "",
                    provider=self.name,
                    score=item.score or 0.0,
                    raw=item.raw or {},
                )
            )
        return normalized


def make_search_provider(
    name: str,
    *,
    config: RunnableConfig | None = None,
) -> SearchProvider:
    """Factory for supported search providers."""

    normalized = (name or "").strip().lower()
    if normalized == "tavily":
        return TavilySearchProvider(config=config)
    if normalized == "duckduckgo":
        return DuckDuckGoSearchProvider()
    if normalized == "serper":
        return SerperSearchProvider(config=config)
    if normalized == "local_mock":
        return LocalMockSearchProvider()
    raise ValueError(f"Unsupported evidence search provider: {name}")
