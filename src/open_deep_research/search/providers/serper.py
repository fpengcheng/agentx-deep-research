"""Serper (Google Search) search provider."""

from __future__ import annotations

import os

import httpx

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.errors import (
    SearchAuthError,
    SearchBadRequestError,
    SearchConfigError,
    SearchNetworkError,
    SearchRateLimitedError,
    SearchTemporaryError,
    SearchTimeoutError,
)
from open_deep_research.search.schema import SearchRequest, SearchResult


class SerperSearchProvider(SearchProvider):
    """Serper.dev Google Search API provider."""

    name = "serper"

    def __init__(
        self,
        api_key: str | None = None,
        endpoint: str = "https://google.serper.dev/search",
        timeout_seconds: float = 20.0,
    ):
        self.api_key = api_key or os.getenv("SERPER_API_KEY")
        if not self.api_key:
            raise SearchConfigError("Missing SERPER_API_KEY")
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds

    async def search(self, request: SearchRequest) -> list[SearchResult]:
        payload = {
            "q": request.query,
            "gl": request.country,
            "hl": request.locale,
            "num": request.max_results,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={
                        "X-API-KEY": self.api_key,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise SearchTimeoutError("Serper request timed out") from exc
        except httpx.HTTPError as exc:
            raise SearchNetworkError(f"Serper network error: {exc}") from exc

        if response.status_code in {401, 403}:
            raise SearchAuthError(
                f"Serper API key invalid or unauthorized (HTTP {response.status_code})"
            )

        if response.status_code == 400:
            raise SearchBadRequestError(
                f"Serper bad request: {response.text[:500]}"
            )

        if response.status_code == 429:
            raise SearchRateLimitedError("Serper rate limited (HTTP 429)")

        if response.status_code >= 500:
            raise SearchTemporaryError(
                f"Serper server error: HTTP {response.status_code}"
            )

        if not response.is_success:
            raise SearchTemporaryError(
                f"Serper unexpected status: HTTP {response.status_code}"
            )

        data = response.json()
        organic = data.get("organic", [])

        results: list[SearchResult] = []
        for index, item in enumerate(organic[: request.max_results], start=1):
            url = item.get("link")
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title") or "",
                    url=url,
                    snippet=item.get("snippet"),
                    published_date=item.get("date"),
                    provider=self.name,
                    rank=index,
                    raw=item if request.include_raw else None,
                )
            )
        return results
