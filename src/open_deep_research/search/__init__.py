"""Unified search abstraction — provider chain with cache and fallback."""

from __future__ import annotations

import os

from open_deep_research.search.base import SearchProvider
from open_deep_research.search.cache import load_from_cache, save_to_cache
from open_deep_research.search.chain import SearchProviderChain
from open_deep_research.search.registry import create_provider
from open_deep_research.search.schema import (
    SearchRequest,
    SearchResponse,
    SearchResult,
)


class SearchClient:
    """Top-level search entry point for the entire project.

    Usage::

        client = create_search_client_from_env()
        response = await client.search(SearchRequest(query="..."))
        for result in response.results:
            print(result.title, result.url)
    """

    def __init__(self, provider_chain: SearchProviderChain) -> None:
        self.chain = provider_chain

    async def search(self, request: SearchRequest) -> SearchResponse:
        # Try provider-level cache first
        for provider in self.chain.providers:
            cached = load_from_cache(provider.name, request)
            if cached is not None:
                return cached

        # Execute through the chain (with built-in fallback)
        response = await self.chain.search(request)

        # Cache the successful result
        save_to_cache(response.provider, request, response)
        return response


def create_search_client(provider_names: list[str]) -> SearchClient:
    """Create a SearchClient from an ordered list of provider names."""
    if not provider_names:
        raise ValueError("provider_names must not be empty")
    providers = [create_provider(name) for name in provider_names]
    return SearchClient(SearchProviderChain(providers))


def create_search_client_from_env() -> SearchClient:
    """Create a SearchClient from environment configuration.

    Reads ``SEARCH_PROVIDER_CHAIN`` (comma-separated) or falls back
    to ``SEARCH_API`` for backward compatibility.
    """
    chain_raw = os.getenv("SEARCH_PROVIDER_CHAIN", "").strip()
    if chain_raw:
        provider_names = [name.strip() for name in chain_raw.split(",") if name.strip()]
    else:
        # Backward-compatible: single SEARCH_API value
        single = os.getenv("SEARCH_API", "serper").strip()
        provider_names = [single]

    return create_search_client(provider_names)


__all__ = [
    "SearchClient",
    "SearchProvider",
    "SearchProviderChain",
    "SearchRequest",
    "SearchResponse",
    "SearchResult",
    "create_search_client",
    "create_search_client_from_env",
    "create_provider",
]
