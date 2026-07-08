"""Helpers for retrieval-only text fields on evidence chunks."""

from __future__ import annotations

import hashlib
from typing import Any

from open_deep_research.evidence.document_models import EvidenceChunkRecord


def retrieval_text_from_chunk(chunk: EvidenceChunkRecord) -> dict[str, Any]:
    payload = chunk.metadata.get("retrieval_text") if chunk.metadata else None
    return payload if isinstance(payload, dict) else {}


def embedding_text_for_chunk(chunk: EvidenceChunkRecord) -> str:
    payload = retrieval_text_from_chunk(chunk)
    text = str(payload.get("embedding_text") or "").strip()
    return text or chunk.text


def fts_text_for_chunk(chunk: EvidenceChunkRecord) -> str:
    payload = retrieval_text_from_chunk(chunk)
    text = str(payload.get("fts_text") or "").strip()
    return text or chunk.text


def embedding_text_hash_for_chunk(chunk: EvidenceChunkRecord) -> str:
    payload = retrieval_text_from_chunk(chunk)
    text_hash = str(payload.get("embedding_text_hash") or "").strip()
    if text_hash:
        return text_hash
    return hashlib.sha256(embedding_text_for_chunk(chunk).encode("utf-8")).hexdigest()
