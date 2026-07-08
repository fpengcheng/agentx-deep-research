"""Tavily search provider (adapted for unified SearchProvider interface)."""

from __future__ import annotations

import os

import httpx

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.errors import (
    SearchAuthError,
    SearchBadRequestError,
    SearchConfigError,
    SearchNetworkError,
    SearchQuotaExceededError,
    SearchRateLimitedError,
    SearchTemporaryError,
    SearchTimeoutError,
)
from open_deep_research.search.schema import SearchRequest, SearchResult


class TavilySearchProvider(SearchProvider):
    """Tavily search API provider, adapted for the unified provider interface."""

    name = "tavily"

    def __init__(
        self,
        api_key: str | None = None,
        endpoint: str = "https://api.tavily.com/search",
        timeout_seconds: float = 30.0,
    ):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        if not self.api_key:
            raise SearchConfigError("Missing TAVILY_API_KEY")
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds

    async def search(self, request: SearchRequest) -> list[SearchResult]:
        payload = {
            "query": request.query,
            "max_results": request.max_results,
            "include_raw_content": False,
            "topic": _search_type_topic(request.search_type),
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.api_key}",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise SearchTimeoutError("Tavily request timed out") from exc
        except httpx.HTTPError as exc:
            raise SearchNetworkError(f"Tavily network error: {exc}") from exc

        if response.status_code in {401, 403}:
            raise SearchAuthError(
                f"Tavily API key invalid or unauthorized (HTTP {response.status_code})"
            )

        if response.status_code == 400:
            raise SearchBadRequestError(
                f"Tavily bad request: {response.text[:500]}"
            )

        if response.status_code == 429:
            raise SearchRateLimitedError("Tavily rate limited (HTTP 429)")

        if response.status_code == 432:
            raise SearchQuotaExceededError("Tavily quota exhausted (HTTP 432)")

        if response.status_code >= 500:
            raise SearchTemporaryError(
                f"Tavily server error: HTTP {response.status_code}"
            )

        if not response.is_success:
            raise SearchTemporaryError(
                f"Tavily unexpected status: HTTP {response.status_code}"
            )

        data = response.json()
        results: list[SearchResult] = []
        for index, item in enumerate(data.get("results", [])[: request.max_results], start=1):
            url = item.get("url")
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title", ""),
                    url=url,
                    snippet=(item.get("content") or item.get("snippet")) or "",
                    provider=self.name,
                    rank=index,
                    score=float(item.get("score") or 0.0),
                    raw=item if request.include_raw else None,
                )
            )
        return results


def _search_type_topic(search_type: str) -> str:
    if search_type == "news":
        return "news"
    return "general"
