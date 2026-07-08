"""Phase 3 evidence-pack construction."""

from __future__ import annotations

import re

from open_deep_research_app.qa.domain.models import EvidencePack, EvidencePackItem
from open_deep_research_app.qa.infrastructure.token_counter import estimate_text_tokens

STOPWORDS = {
    "about",
    "after",
    "also",
    "does",
    "from",
    "have",
    "how",
    "into",
    "only",
    "that",
    "the",
    "their",
    "there",
    "this",
    "what",
    "when",
    "where",
    "which",
    "with",
    "work",
    "works",
}


def _query_terms(*queries: str) -> set[str]:
    terms: set[str] = set()
    for query in queries:
        for token in re.findall(r"[A-Za-z0-9_]{3,}", query.lower()):
            if token not in STOPWORDS:
                terms.add(token)
    return terms


def _has_minimum_query_overlap(text: str, terms: set[str]) -> bool:
    if not terms:
        return True
    normalized = text.lower()
    return any(term in normalized for term in terms)


class EvidencePackBuilder:
    def __init__(self, *, parent_context_expander) -> None:
        self.parent_context_expander = parent_context_expander

    def build(
        self,
        *,
        qa_run_id: str,
        workspace_id: str,
        conversation_id: str,
        original_query: str,
        retrieval_query: str,
        source_scope,
        retrieval_result: dict,
        settings,
        store,
    ) -> EvidencePack:
        selected_chunks: list[EvidencePackItem] = []
        total_tokens = 0
        seen_chunk_ids: set[str] = set()
        per_source: dict[str, int] = {}
        per_document: dict[str, int] = {}
        query_terms = _query_terms(original_query, retrieval_query)
        irrelevant_candidates = 0

        for item in retrieval_result["results"]:
            if item.chunk_id in seen_chunk_ids:
                continue
            if not item.citation_safe:
                continue
            if not _has_minimum_query_overlap(item.text, query_terms):
                irrelevant_candidates += 1
                continue
            if per_source.get(item.workspace_source_id, 0) >= settings.max_chunks_per_source:
                continue
            if per_document.get(item.document_id, 0) >= settings.max_chunks_per_document:
                continue
            token_count = estimate_text_tokens(item.text)
            if len(selected_chunks) >= settings.evidence_max_chunks:
                break
            if total_tokens + token_count > settings.evidence_token_budget:
                break
            selected_chunks.append(
                EvidencePackItem(
                    chunk_id=item.chunk_id,
                    document_id=item.document_id,
                    workspace_source_id=item.workspace_source_id,
                    source_title=item.source_title,
                    source_type=item.source_type,
                    source_url=item.source_url,
                    storage_key=item.storage_key,
                    page_num=item.page_num,
                    section_title=item.section_title,
                    text=item.text,
                    parent_chunk_id=item.parent_chunk_id,
                    parent_context=self.parent_context_expander.expand(
                        store=store,
                        chunk_id=item.chunk_id,
                    ),
                    score=item.score,
                    citation_safe=item.citation_safe,
                    global_evidence_ref=item.global_evidence_ref,
                    token_count=token_count,
                )
            )
            total_tokens += token_count
            seen_chunk_ids.add(item.chunk_id)
            per_source[item.workspace_source_id] = per_source.get(item.workspace_source_id, 0) + 1
            per_document[item.document_id] = per_document.get(item.document_id, 0) + 1

        return EvidencePack(
            qa_run_id=qa_run_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            original_query=original_query,
            retrieval_query=retrieval_query,
            source_scope=source_scope,
            selected_chunks=selected_chunks,
            retrieval_profile=retrieval_result["profile"],
            retrieval_trace=retrieval_result["trace"],
            total_evidence_tokens=total_tokens,
            warnings=[
                *list(retrieval_result["trace"].warnings),
                *(
                    ["INSUFFICIENT_QUERY_RELEVANCE"]
                    if irrelevant_candidates and not selected_chunks
                    else []
                ),
            ],
        )
