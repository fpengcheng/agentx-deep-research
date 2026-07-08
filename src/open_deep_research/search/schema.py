"""Unified search request/response models for all search providers."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Normalized search request accepted by all providers."""

    query: str = Field(..., min_length=1)
    max_results: int = Field(default=10, ge=1, le=50)
    search_type: Literal["web", "news", "scholar", "images"] = "web"
    country: str = "us"
    locale: str = "en"
    freshness_days: int | None = None
    include_raw: bool = False


class SearchResult(BaseModel):
    """One search result, normalized across providers."""

    title: str
    url: str
    snippet: str | None = None
    published_date: str | None = None
    provider: str
    rank: int | None = None
    score: float | None = None
    raw: dict[str, Any] | None = None


class SearchResponse(BaseModel):
    """Normalized response produced by the search client."""

    query: str
    provider: str
    results: list[SearchResult]
    cached: bool = False
    fallback_from: str | None = None
    latency_ms: float | None = None
    provider_attempts: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
