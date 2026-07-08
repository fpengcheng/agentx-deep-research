"""Abstract search provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from open_deep_research.search.schema import SearchRequest, SearchResult


class SearchProvider(ABC):
    """Abstract interface for all search providers.

    Each provider is responsible for:
    1. Calling its own API
    2. Converting raw provider responses into ``SearchResult``
    3. Mapping provider-level HTTP/exceptions into ``search.errors`` exceptions
    """

    name: str

    @abstractmethod
    async def search(self, request: SearchRequest) -> list[SearchResult]:
        """Execute a search against this provider's backend.

        Raises:
            search.errors.SearchError: Subclasses for auth / rate-limit / timeout etc.
        """
        raise NotImplementedError
