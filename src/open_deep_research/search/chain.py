"""Provider chain with intelligent fallback and per-provider retry."""

from __future__ import annotations

import asyncio
import logging
import random
import time

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.errors import (
    FALLBACK_ERRORS,
    SearchAuthError,
    SearchConfigError,
    SearchError,
    SearchProviderChainError,
    SearchQuotaExceededError,
    SearchRateLimitedError,
)
from open_deep_research.search.schema import SearchRequest, SearchResponse

logger = logging.getLogger(__name__)

RATE_LIMIT_ERRORS = (SearchRateLimitedError, SearchQuotaExceededError)
AUTH_ERRORS = (SearchAuthError, SearchConfigError)


class SearchProviderChain:
    """Execute providers in sequence with per-provider retry and error-aware fallback.

    Each provider is retried up to ``retry_attempts`` times.  Rate-limit /
    quota errors skip the remaining retries for the current provider and move
    to the next.  Auth / config errors raise immediately — there is no point
    in retrying or falling back.
    """

    def __init__(
        self,
        providers: list[SearchProvider],
        *,
        retry_attempts: int = 2,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not providers:
            raise ValueError("SearchProviderChain requires at least one provider")
        self.providers = providers
        self.provider_names = [p.name for p in providers]
        self.retry_attempts = max(1, retry_attempts)
        self.timeout_seconds = max(1.0, timeout_seconds)

    async def search(self, request: SearchRequest) -> SearchResponse:
        errors: list[str] = []
        fallback_from: str | None = None
        all_attempts: list[dict[str, object]] = []

        for provider in self.providers:
            provider_attempts: list[dict[str, object]] = []

            for attempt in range(1, self.retry_attempts + 1):
                try:
                    started = time.monotonic()
                    results = await asyncio.wait_for(
                        provider.search(request),
                        timeout=self.timeout_seconds,
                    )
                    latency_ms = (time.monotonic() - started) * 1000

                    provider_attempts.append(
                        {
                            "provider": provider.name,
                            "attempt": attempt,
                            "status": "success",
                            "result_count": len(results),
                            "latency_ms": round(latency_ms, 1),
                        }
                    )
                    all_attempts.extend(provider_attempts)

                    logger.info(
                        "search_success",
                        extra={
                            "provider": provider.name,
                            "query": request.query,
                            "attempt": attempt,
                            "result_count": len(results),
                            "latency_ms": round(latency_ms, 1),
                            "fallback_from": fallback_from,
                        },
                    )

                    return SearchResponse(
                        query=request.query,
                        provider=provider.name,
                        results=results,
                        cached=False,
                        fallback_from=fallback_from,
                        latency_ms=round(latency_ms, 1),
                        provider_attempts=list(all_attempts),
                        errors=list(errors),
                    )

                except TimeoutError:
                    provider_attempts.append(
                        {
                            "provider": provider.name,
                            "attempt": attempt,
                            "status": "timeout",
                            "result_count": 0,
                        }
                    )
                    error_msg = (
                        f"{provider.name}: timeout after {self.timeout_seconds:.0f}s "
                        f"(attempt {attempt}/{self.retry_attempts})"
                    )
                    errors.append(error_msg)
                    if attempt < self.retry_attempts:
                        await asyncio.sleep(
                            min(2 ** (attempt - 1), 8) + random.uniform(0, 0.5)
                        )

                except RATE_LIMIT_ERRORS as exc:
                    provider_attempts.append(
                        {
                            "provider": provider.name,
                            "attempt": attempt,
                            "status": "rate_limited",
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "result_count": 0,
                        }
                    )
                    error_msg = f"{provider.name}: {type(exc).__name__}: {exc}"
                    errors.append(error_msg)
                    all_attempts.extend(provider_attempts)
                    break  # skip remaining retries for this provider

                except AUTH_ERRORS:
                    raise

                except FALLBACK_ERRORS as exc:
                    provider_attempts.append(
                        {
                            "provider": provider.name,
                            "attempt": attempt,
                            "status": "error",
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "result_count": 0,
                        }
                    )
                    error_msg = f"{provider.name}: {type(exc).__name__}: {exc}"
                    errors.append(error_msg)
                    if attempt < self.retry_attempts:
                        await asyncio.sleep(
                            min(2 ** (attempt - 1), 8) + random.uniform(0, 0.5)
                        )

                except SearchError:
                    raise

            all_attempts.extend(provider_attempts)

            logger.warning(
                "search_provider_fallback",
                extra={
                    "from_provider": provider.name,
                    "query": request.query,
                    "attempts": provider_attempts,
                },
            )

            fallback_from = provider.name

        logger.error(
            "search_all_providers_failed",
            extra={
                "query": request.query,
                "provider_chain": self.provider_names,
                "errors": errors,
            },
        )

        raise SearchProviderChainError(
            "All search providers failed. Errors: " + " | ".join(errors[-5:])
        )
