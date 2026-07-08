"""Provider router with unified SearchClient-based retrieval."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

from langchain_core.runnables import RunnableConfig

from open_deep_research.evidence import search_provider as search_provider_module
from open_deep_research.evidence.schema import RetrievalResult, SearchResult
from open_deep_research.search.errors import (
    SearchAuthError,
    SearchConfigError,
    SearchQuotaExceededError,
    SearchRateLimitedError,
)
from open_deep_research.search.schema import SearchRequest as UnifiedSearchRequest

logger = logging.getLogger(__name__)

RATE_LIMIT_ERRORS = (SearchRateLimitedError, SearchQuotaExceededError)
AUTH_ERRORS = (SearchAuthError, SearchConfigError)


def _dedupe_results(results: list[SearchResult]) -> list[SearchResult]:
    deduped: list[SearchResult] = []
    seen_urls: set[str] = set()
    for result in results:
        url = result.url.strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        deduped.append(result)
    return deduped


def _count_effective_sources(results: list[SearchResult]) -> int:
    effective = 0
    for result in results:
        if result.url.startswith("http") and (result.title.strip() or result.snippet.strip()):
            effective += 1
    return effective


def _normalize_provider_query(query: str, *, max_chars: int = 380) -> str:
    normalized = re.sub(r"\s+", " ", query).strip()
    if len(normalized) <= max_chars:
        return normalized
    shortened = normalized[:max_chars].rsplit(" ", 1)[0].strip()
    return shortened or normalized[:max_chars].strip()


def _status_for_effective_sources(
    *,
    effective_source_count: int,
    source_count: int,
    min_effective_sources: int,
) -> str:
    if effective_source_count >= min_effective_sources:
        return "success"
    if effective_source_count > 0 or source_count > 0:
        return "partial"
    return "failed"


class ProviderRouter:
    """Retrieve search results through the unified SearchClient provider chain."""

    def __init__(
        self,
        *,
        primary_provider: str = "",
        fallback_providers: list[str] | None = None,
        provider_chain: list[str] | None = None,
        max_results: int = 5,
        min_effective_sources: int = 2,
        retry_attempts: int = 1,
        timeout_seconds: int = 30,
        config: RunnableConfig | None = None,
    ) -> None:
        self.primary_provider = primary_provider
        self.fallback_providers = fallback_providers if fallback_providers is not None else ["local_mock"]
        self.provider_chain = provider_chain
        self.max_results = max_results
        self.min_effective_sources = min_effective_sources
        self.retry_attempts = max(1, retry_attempts)
        self.timeout_seconds = max(1, timeout_seconds)
        self.config = config

    def _provider_names(self) -> list[str]:
        if self.provider_chain:
            return [name for name in self.provider_chain if name]

        all_providers = [self.primary_provider, *self.fallback_providers]
        seen: list[str] = []
        for name in all_providers:
            if name and name not in seen:
                seen.append(name)
        return seen

    async def retrieve(self, *, task_id: str, query: str) -> RetrievalResult:
        """Execute provider-chain retrieval with legacy-provider compatibility."""
        provider_query = _normalize_provider_query(query)
        query_was_truncated = provider_query != re.sub(r"\s+", " ", query).strip()
        provider_names = self._provider_names()

        if not provider_names:
            return RetrievalResult(
                task_id=task_id,
                query=query,
                provider="none",
                retrieval_status="failed",
                fallback_used=False,
                source_count=0,
                effective_source_count=0,
                search_errors=["No search providers configured"],
                results=[],
                provider_query=provider_query,
                query_was_truncated=query_was_truncated,
                provider_attempts=[],
            )

        search_errors: list[str] = []
        provider_attempts: list[dict[str, Any]] = []
        fallback_from: str | None = None

        for provider_index, provider_name in enumerate(provider_names):
            try:
                provider = search_provider_module.make_search_provider(
                    provider_name,
                    config=self.config,
                )
            except Exception as exc:
                search_errors.append(f"create_provider({provider_name}): {exc}")
                provider_attempts.append(
                    {
                        "provider": provider_name,
                        "status": "failed",
                        "fallback_provider": provider_index > 0,
                        "attempts": [
                            {
                                "attempt": 0,
                                "status": "error",
                                "error": str(exc),
                                "error_type": type(exc).__name__,
                            }
                        ],
                    }
                )
                fallback_from = provider_name
                continue

            attempts: list[dict[str, Any]] = []
            for attempt in range(1, self.retry_attempts + 1):
                started = time.monotonic()
                try:
                    raw_results = await asyncio.wait_for(
                        self._search_provider(provider, provider_query),
                        timeout=float(self.timeout_seconds),
                    )
                    latency_ms = round((time.monotonic() - started) * 1000, 1)
                    results = self._normalize_results(raw_results, provider_name)
                    results = _dedupe_results(results)
                    source_count = len(results)
                    effective_source_count = _count_effective_sources(results)
                    status = _status_for_effective_sources(
                        effective_source_count=effective_source_count,
                        source_count=source_count,
                        min_effective_sources=self.min_effective_sources,
                    )
                    attempts.append(
                        {
                            "attempt": attempt,
                            "status": "success",
                            "result_count": source_count,
                            "latency_ms": latency_ms,
                        }
                    )
                    provider_attempts.append(
                        {
                            "provider": provider_name,
                            "status": "success",
                            "fallback_provider": provider_index > 0,
                            "attempts": attempts,
                            "result_count": source_count,
                        }
                    )
                    return RetrievalResult(
                        task_id=task_id,
                        query=query,
                        provider=provider_name,
                        retrieval_status=status,
                        fallback_used=fallback_from is not None,
                        source_count=source_count,
                        effective_source_count=effective_source_count,
                        search_errors=search_errors,
                        results=results,
                        provider_query=provider_query,
                        query_was_truncated=query_was_truncated,
                        provider_attempts=provider_attempts,
                    )
                except TimeoutError:
                    message = (
                        f"{provider_name}: timeout after {self.timeout_seconds:.2f}s "
                        f"(attempt {attempt}/{self.retry_attempts})"
                    )
                    search_errors.append(message)
                    attempts.append(
                        {
                            "attempt": attempt,
                            "status": "timeout",
                            "error": message,
                            "error_type": "TimeoutError",
                            "result_count": 0,
                        }
                    )
                except RATE_LIMIT_ERRORS as exc:
                    message = f"{provider_name}: {type(exc).__name__}: {exc}"
                    search_errors.append(message)
                    attempts.append(
                        {
                            "attempt": attempt,
                            "status": "rate_limited",
                            "error": str(exc),
                            "error_type": type(exc).__name__,
                            "result_count": 0,
                        }
                    )
                    break
                except AUTH_ERRORS:
                    raise
                except Exception as exc:
                    message = (
                        f"{provider_name}: {type(exc).__name__}: {exc} "
                        f"(attempt {attempt}/{self.retry_attempts})"
                    )
                    search_errors.append(message)
                    attempts.append(
                        {
                            "attempt": attempt,
                            "status": "error",
                            "error": str(exc),
                            "error_type": type(exc).__name__,
                            "result_count": 0,
                        }
                    )

            provider_attempts.append(
                {
                    "provider": provider_name,
                    "status": "failed",
                    "fallback_provider": provider_index > 0,
                    "attempts": attempts,
                    "result_count": 0,
                }
            )
            fallback_from = provider_name

        return RetrievalResult(
            task_id=task_id,
            query=query,
            provider=provider_names[-1],
            retrieval_status="failed",
            fallback_used=len(provider_names) > 1,
            source_count=0,
            effective_source_count=0,
            search_errors=search_errors,
            results=[],
            provider_query=provider_query,
            query_was_truncated=query_was_truncated,
            provider_attempts=provider_attempts,
        )

    async def _search_provider(self, provider: Any, provider_query: str) -> list[Any]:
        try:
            return await provider.search(provider_query, max_results=self.max_results)
        except TypeError:
            response = await provider.search(
                UnifiedSearchRequest(query=provider_query, max_results=self.max_results)
            )
            if hasattr(response, "results"):
                return list(response.results)
            return list(response)

    @staticmethod
    def _normalize_results(raw_results: list[Any], provider_name: str) -> list[SearchResult]:
        return [
            SearchResult(
                title=getattr(item, "title", "") or "",
                url=getattr(item, "url", "") or "",
                snippet=getattr(item, "snippet", "") or "",
                provider=getattr(item, "provider", None) or provider_name,
                score=getattr(item, "score", None) or 0.0,
                raw=getattr(item, "raw", None) or {},
            )
            for item in raw_results
        ]
