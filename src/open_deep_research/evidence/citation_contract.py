"""Shared helpers for deciding whether a chunk may be cited."""

from __future__ import annotations

from typing import Any


def get_metadata(obj: Any) -> dict:
    """Return metadata for dict or object-like payloads."""

    if obj is None:
        return {}
    if isinstance(obj, dict):
        metadata = obj.get("metadata")
        if isinstance(metadata, dict):
            return metadata
        fallback = {
            key: obj.get(key)
            for key in ("chunk_level", "should_cite", "child_chunk_ids", "children")
            if key in obj
        }
        return fallback
    metadata = getattr(obj, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def get_chunk_id(obj: Any) -> str | None:
    if obj is None:
        return None
    if isinstance(obj, dict):
        raw = obj.get("chunk_id") or obj.get("id")
    else:
        raw = getattr(obj, "chunk_id", None) or getattr(obj, "id", None)
    if raw is None:
        return None
    value = str(raw).strip()
    return value or None


def is_parent_chunk(obj: Any) -> bool:
    return get_metadata(obj).get("chunk_level") == "parent"


def should_cite_chunk(obj: Any) -> bool:
    metadata = get_metadata(obj)
    if metadata.get("should_cite") is False:
        return False
    if metadata.get("chunk_level") == "parent":
        return False
    return True


def get_child_chunk_ids(obj: Any) -> list[str]:
    metadata = get_metadata(obj)
    raw_ids = metadata.get("child_chunk_ids") or metadata.get("children") or []
    if isinstance(raw_ids, str):
        raw_ids = [raw_ids]
    if isinstance(raw_ids, list):
        return [str(item).strip() for item in raw_ids if str(item).strip()]
    return []


def citation_rejection_reason(obj: Any) -> str | None:
    metadata = get_metadata(obj)
    if metadata.get("should_cite") is False:
        return "should_cite_false"
    if metadata.get("chunk_level") == "parent":
        return "parent_chunk_non_citable"
    return None
