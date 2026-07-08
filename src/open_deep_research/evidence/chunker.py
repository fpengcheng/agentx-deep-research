"""Chunk search results into deduplicated evidence candidates."""

from __future__ import annotations

import hashlib

from open_deep_research.evidence.schema import EvidenceCandidate, SearchResult


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """Split text into overlapping chunks."""

    normalized = " ".join((text or "").split())
    if not normalized:
        return []
    if len(normalized) <= chunk_size:
        return [normalized]

    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    start = 0
    while start < len(normalized):
        chunk = normalized[start : start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        if start + chunk_size >= len(normalized):
            break
        start += step
    return chunks


def chunk_search_results(
    *,
    task_id: str,
    query: str,
    results: list[SearchResult],
    chunk_size: int = 800,
    overlap: int = 100,
    min_chunk_length: int = 40,
) -> list[EvidenceCandidate]:
    """Convert search results into chunked evidence candidates."""

    candidates: list[EvidenceCandidate] = []
    seen: set[tuple[str, str]] = set()

    for result in results:
        base_text = "\n".join(
            [
                f"Title: {result.title.strip()}",
                f"Snippet: {result.snippet.strip()}",
                f"URL: {result.url.strip()}",
            ]
        ).strip()
        for chunk in chunk_text(base_text, chunk_size=chunk_size, overlap=overlap):
            if len(chunk.strip()) < min_chunk_length:
                continue
            chunk_hash = hashlib.sha1(chunk.encode("utf-8")).hexdigest()
            dedupe_key = (result.url.strip(), chunk_hash)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            candidates.append(
                EvidenceCandidate(
                    task_id=task_id,
                    query=query,
                    source_url=result.url.strip(),
                    title=result.title.strip() or "Untitled result",
                    chunk_text=chunk.strip(),
                    summary=result.snippet.strip(),
                    search_provider=result.provider,
                    score=result.score,
                    dedupe_key=f"{result.url.strip()}#{chunk_hash}",
                )
            )

    return candidates
