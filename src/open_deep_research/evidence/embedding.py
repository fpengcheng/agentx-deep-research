"""Simple embedding and similarity helpers for evidence compression."""

from __future__ import annotations

import hashlib
import math
import re

import numpy as np


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def mock_embed_text(text: str, *, dimensions: int = 64) -> list[float]:
    """Create a deterministic mock embedding from token hashes.

    WARNING: This is a deterministic mock — never use in production retrieval.
    Use ``evidence.embeddings.embed_with_fallback()`` for real embeddings.
    """

    vector = np.zeros(dimensions, dtype=float)
    tokens = _tokenize(text)
    if not tokens:
        return vector.tolist()
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1 if digest[4] % 2 == 0 else -1
        weight = 1.0 + (digest[5] / 255.0)
        vector[bucket] += sign * weight
    norm = np.linalg.norm(vector)
    if norm > 0:
        vector = vector / norm
    return vector.tolist()


def mock_embed_texts(texts: list[str], *, dimensions: int = 64) -> list[list[float]]:
    """Embed multiple texts with the deterministic mock embedding.

    WARNING: This is a deterministic mock — never use in production retrieval.
    """

    return [mock_embed_text(text, dimensions=dimensions) for text in texts]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity with numerical stability."""

    a_arr = np.array(a, dtype=float)
    b_arr = np.array(b, dtype=float)
    denom = float(np.linalg.norm(a_arr) * np.linalg.norm(b_arr)) + 1e-8
    if math.isclose(denom, 0.0):
        return 0.0
    return float(np.dot(a_arr, b_arr) / denom)


def rank_by_similarity(
    query: str,
    docs: list[str],
    *,
    top_k: int = 30,
    dimensions: int = 64,
) -> list[tuple[int, float]]:
    """Return doc indexes sorted by descending similarity to the query."""

    query_embedding = mock_embed_text(query, dimensions=dimensions)
    doc_embeddings = mock_embed_texts(docs, dimensions=dimensions)
    scored = [
        (index, cosine_similarity(query_embedding, embedding))
        for index, embedding in enumerate(doc_embeddings)
    ]
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


# Backward-compatible aliases — use mock_embed_text / mock_embed_texts directly.
embed_text = mock_embed_text
embed_texts = mock_embed_texts
