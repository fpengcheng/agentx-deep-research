"""Unified search error hierarchy for provider-level error handling and fallback."""

from __future__ import annotations


class SearchError(Exception):
    """Base class for all search errors."""


class SearchConfigError(SearchError):
    """Invalid or missing search configuration (missing API key, etc.)."""


class SearchAuthError(SearchError):
    """API key invalid or unauthorized (401/403)."""


class SearchBadRequestError(SearchError):
    """Bad request caused by invalid parameters (400)."""


class SearchRateLimitedError(SearchError):
    """Provider rate limited the request (429 / DDG 202 ratelimit)."""


class SearchQuotaExceededError(SearchError):
    """Provider quota exhausted (Tavily 432)."""


class SearchTimeoutError(SearchError):
    """Provider request timed out."""


class SearchNetworkError(SearchError):
    """Network or transport error."""


class SearchTemporaryError(SearchError):
    """Temporary provider error, safe to fallback (5xx)."""


class SearchProviderChainError(SearchError):
    """All providers in the chain failed."""


FALLBACK_ERRORS: tuple[type[SearchError], ...] = (
    SearchRateLimitedError,
    SearchQuotaExceededError,
    SearchTimeoutError,
    SearchNetworkError,
    SearchTemporaryError,
)
"""Errors that trigger provider-level fallback to the next provider in the chain."""

NON_FALLBACK_ERRORS: tuple[type[SearchError], ...] = (
    SearchAuthError,
    SearchBadRequestError,
    SearchConfigError,
)
"""Errors that should NOT fallback — they indicate a configuration problem."""
