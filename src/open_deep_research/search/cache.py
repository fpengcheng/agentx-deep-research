"""Simple file-based search cache with configurable TTL."""

from __future__ import annotations

import hashlib
import json
import os
import time as time_module
from pathlib import Path
from typing import Any

from open_deep_research.search.schema import SearchRequest, SearchResponse


def _cache_config() -> tuple[bool, Path, float]:
    enabled = os.getenv("SEARCH_CACHE_ENABLED", "true").strip().lower() == "true"
    cache_dir = Path(os.getenv("SEARCH_CACHE_DIR", ".cache/search"))
    ttl = float(os.getenv("SEARCH_CACHE_TTL_SECONDS", "604800"))  # 7 days
    return enabled, cache_dir, ttl


def build_cache_key(provider: str, request: SearchRequest) -> str:
    """Build a deterministic cache key from provider + normalized request fields."""
    payload: dict[str, Any] = {
        "provider": provider,
        "query": request.query,
        "max_results": request.max_results,
        "search_type": request.search_type,
        "country": request.country,
        "locale": request.locale,
        "freshness_days": request.freshness_days,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_path(cache_dir: Path, cache_key: str) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{cache_key}.json"


def load_from_cache(provider: str, request: SearchRequest) -> SearchResponse | None:
    """Return a cached response if it exists and is not expired."""
    enabled, cache_dir, ttl = _cache_config()
    if not enabled:
        return None

    key = build_cache_key(provider, request)
    path = _cache_path(cache_dir, key)
    if not path.exists():
        return None

    age = time_module.time() - path.stat().st_mtime
    if age > ttl:
        path.unlink(missing_ok=True)
        return None

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return SearchResponse(**{**payload, "cached": True})
    except Exception:
        return None


def save_to_cache(
    provider: str, request: SearchRequest, response: SearchResponse
) -> None:
    """Persist a successful search response to the file cache."""
    enabled, cache_dir, _ttl = _cache_config()
    if not enabled:
        return

    key = build_cache_key(provider, request)
    path = _cache_path(cache_dir, key)
    payload = response.model_dump(mode="json")
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def clear_cache(cache_dir: str | None = None) -> int:
    """Delete all cached search responses. Returns count of deleted files."""
    dir_path = Path(cache_dir or os.getenv("SEARCH_CACHE_DIR", ".cache/search"))
    if not dir_path.exists():
        return 0

    count = 0
    for f in dir_path.glob("*.json"):
        f.unlink()
        count += 1
    return count
