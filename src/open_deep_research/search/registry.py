"""Provider registry — maps name strings to SearchProvider instances."""

from __future__ import annotations

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.errors import SearchConfigError
from open_deep_research.search.providers.duckduckgo import DuckDuckGoSearchProvider
from open_deep_research.search.providers.serper import SerperSearchProvider
from open_deep_research.search.providers.tavily import TavilySearchProvider
from open_deep_research.search.schema import SearchResult as UnifiedResult


def create_provider(name: str) -> SearchProvider:
    """Create a search provider by name.

    All providers are created with defaults from environment variables.
    New providers only need to be added here — no changes to business logic.
    """
    normalized = name.lower().strip()

    if normalized == "serper":
        return SerperSearchProvider()

    if normalized == "tavily":
        return TavilySearchProvider()

    if normalized in {"duckduckgo", "ddg"}:
        return DuckDuckGoSearchProvider()

    if normalized == "local_mock":
        return _create_mock_provider()

    raise SearchConfigError(
        f"Unsupported search provider: {name}. "
        f"Supported: serper, tavily, duckduckgo, local_mock"
    )


def create_provider_with_fallback(name: str) -> SearchProvider:
    """Try to create a provider, falling back to legacy make_search_provider.

    The legacy path is kept for backward compatibility with test monkeypatching
    and custom provider names that are not registered in the search module.
    """
    try:
        return create_provider(name)
    except SearchConfigError:
        from open_deep_research.evidence.search_provider import (
            make_search_provider,
        )

        legacy = make_search_provider(name)

        class LegacyProviderAdapter(SearchProvider):
            _name = name

            @property
            def name(self) -> str:
                return self._name

            async def search(self, request):
                from open_deep_research.search.schema import SearchResult

                results = await legacy.search(request.query, max_results=request.max_results)
                return [
                    SearchResult(
                        title=r.title,
                        url=r.url,
                        snippet=r.snippet,
                        provider=name,
                        score=r.score,
                        raw=r.raw,
                    )
                    for r in results
                ]

        return LegacyProviderAdapter()


def _create_mock_provider() -> SearchProvider:
    from open_deep_research.evidence.search_provider import make_search_provider

    legacy = make_search_provider("local_mock")

    class MockProviderAdapter(SearchProvider):
        name = "local_mock"

        async def search(self, request):
            results = await legacy.search(request.query, max_results=request.max_results)
            return [
                UnifiedResult(
                    title=r.title,
                    url=r.url,
                    snippet=r.snippet,
                    provider="local_mock",
                    score=r.score,
                    raw=r.raw,
                )
                for r in results
            ]

    return MockProviderAdapter()
