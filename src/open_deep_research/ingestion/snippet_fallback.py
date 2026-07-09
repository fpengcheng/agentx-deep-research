"""Weak evidence fallback built from search-result snippets."""

from __future__ import annotations

from typing import Any

from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.evidence.quality import determine_initial_evidence_quality


def write_snippet_fallback_to_store(
    *,
    store: EvidenceStore,
    task_id: str,
    query: str,
    title: str,
    source_url: str,
    snippet: str,
    search_provider: str,
    retrieval_status: str,
    score: float,
    embedding_path: str,
    metadata: dict[str, Any],
) -> None:
    initial_quality, initial_reason = determine_initial_evidence_quality(
        retrieval_status=retrieval_status,
        evidence={
            "source_url": source_url,
            "title": title,
            "chunk_text": snippet,
            "summary": snippet[:400],
            "search_provider": search_provider,
            "score": score,
            "is_external_source": source_url.startswith("http"),
        },
    )
    merged_metadata = {
        **metadata,
        "fetch_status": "failed",
        "evidence_source": "search_snippet",
        "evidence_level": 1,
        "claim_bindable": False,
        "citation_safe": False,
        "is_snippet_fallback": True,
        "source_provider": search_provider,
    }
    store.add_evidence(
        task_id=task_id,
        query=query,
        source_url=source_url,
        title=title,
        chunk_text=snippet,
        summary=snippet[:400],
        search_provider=search_provider,
        retrieval_status=retrieval_status,
        evidence_quality=initial_quality,
        evidence_quality_reason=initial_reason,
        is_external_source=source_url.startswith("http"),
        selected_stage="snippet_fallback",
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path=embedding_path,
        score=score,
        metadata=merged_metadata,
    )
