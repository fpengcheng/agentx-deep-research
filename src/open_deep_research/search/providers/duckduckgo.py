"""DuckDuckGo search provider (adapted for unified SearchProvider interface)."""

from __future__ import annotations

import asyncio

from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.errors import (
    SearchNetworkError,
    SearchRateLimitedError,
    SearchTemporaryError,
)
from open_deep_research.search.schema import SearchRequest, SearchResult


class DuckDuckGoSearchProvider(SearchProvider):
    """DuckDuckGo text search provider using the ddgs package."""

    name = "duckduckgo"

    def __init__(
        self,
        region: str = "wt-wt",
        safesearch: str = "moderate",
    ):
        self.region = region
        self.safesearch = safesearch

    async def search(self, request: SearchRequest) -> list[SearchResult]:
        def _search() -> list[dict]:
            last_error: Exception | None = None
            for backend in ("lite", "html", "auto"):
                try:
                    with DDGS() as ddgs:
                        return list(
                            ddgs.text(
                                keywords=request.query,
                                region=self.region,
                                safesearch=self.safesearch,
                                backend=backend,
                                max_results=request.max_results,
                            )
                        )
                except DuckDuckGoSearchException as exc:
                    last_error = exc
                    continue
            if last_error:
                raise last_error
            return []

        try:
            raw_results = await asyncio.to_thread(_search)
        except DuckDuckGoSearchException as exc:
            msg = str(exc).lower()
            if "ratelimit" in msg or "202" in msg:
                raise SearchRateLimitedError(
                    "DuckDuckGo rate limited (202 Ratelimit)"
                ) from exc
            raise SearchTemporaryError(
                f"DuckDuckGo search failed: {exc}"
            ) from exc
        except Exception as exc:
            raise SearchNetworkError(
                f"DuckDuckGo network error: {exc}"
            ) from exc

        results: list[SearchResult] = []
        for index, item in enumerate(raw_results[: request.max_results], start=1):
            url = item.get("href", "").strip()
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title", "Untitled result").strip(),
                    url=url,
                    snippet=item.get("body", "").strip(),
                    provider=self.name,
                    rank=index,
                    raw=dict(item) if request.include_raw else None,
                )
            )
        return results
