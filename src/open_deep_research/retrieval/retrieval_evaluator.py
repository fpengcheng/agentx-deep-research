"""Heuristic evidence evaluator for chunk-level retrieval."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from pydantic import BaseModel

from open_deep_research.evidence import (
    DocumentRecord,
    EvidenceChunkRecord,
    effective_source_constraint_score,
)


class EvidenceEvaluationResult(BaseModel):
    """Evaluation scores for one retrieved evidence chunk."""

    chunk_id: str
    relevance_score: float
    support_potential_score: float
    source_quality_score: float
    source_constraint_score: float
    freshness_score: float
    rationale: str


class EvidenceEvaluator:
    """Low-cost evaluator that scores chunks without extra model calls."""

    def evaluate_chunks(
        self,
        *,
        task_brief: str,
        chunks: list[EvidenceChunkRecord],
        documents_by_id: dict[str, DocumentRecord],
    ) -> list[EvidenceEvaluationResult]:
        """Score chunks with deterministic heuristics."""

        query_terms = _token_set(task_brief)
        results: list[EvidenceEvaluationResult] = []
        for chunk in chunks:
            document = documents_by_id[chunk.document_id]
            chunk_terms = _token_set(chunk.text)
            relevance = _overlap_score(query_terms, chunk_terms)
            support_potential = _support_potential(chunk.text, relevance)
            source_quality = _source_quality(document)
            source_constraint = effective_source_constraint_score(document)
            freshness = _freshness(document)
            results.append(
                EvidenceEvaluationResult(
                    chunk_id=chunk.chunk_id,
                    relevance_score=relevance,
                    support_potential_score=support_potential,
                    source_quality_score=source_quality,
                    source_constraint_score=source_constraint,
                    freshness_score=freshness,
                    rationale=(
                        "Heuristic score from lexical overlap, support signals, "
                        "source family, source constraints, and freshness."
                    ),
                )
            )
        return results


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u4e00-\u9fff]{2,}", (text or "").lower()))


def _overlap_score(query_terms: set[str], chunk_terms: set[str]) -> float:
    if not query_terms or not chunk_terms:
        return 0.0
    overlap = len(query_terms & chunk_terms)
    return _clamp(overlap / max(len(query_terms), 1))


def _support_potential(text: str, relevance: float) -> float:
    score = 0.35 + (0.45 * relevance)
    if re.search(r"\b(19|20)\d{2}\b", text):
        score += 0.08
    if re.search(r"\d", text):
        score += 0.05
    if re.search(r"\b(therefore|because|study|report|dataset|metric|benchmark)\b", text.lower()):
        score += 0.07
    if len(text.split()) < 35:
        score -= 0.12
    return _clamp(score)


def _source_quality(document: DocumentRecord) -> float:
    family_scores = {
        "peer_reviewed_journal": 1.0,
        "official_doc": 0.92,
        "academic_preprint": 0.82,
        "company_doc": 0.76,
        "code": 0.72,
        "news": 0.62,
        "web": 0.58,
        "local": 0.55,
        "unknown": 0.45,
    }
    base = family_scores.get(document.source_family, 0.45)
    if document.credibility_score > 0:
        base = (base + document.credibility_score) / 2
    return _clamp(base)


def _freshness(document: DocumentRecord) -> float:
    if document.freshness_score > 0:
        return _clamp(document.freshness_score)
    year = _extract_year(document.published_at or document.fetched_at)
    if year is None:
        return 0.55
    current_year = datetime.now(UTC).year
    age = max(0, current_year - year)
    if age <= 1:
        return 1.0
    if age <= 3:
        return 0.85
    if age <= 5:
        return 0.7
    if age <= 10:
        return 0.5
    return 0.35


def _extract_year(value: str | None) -> int | None:
    match = re.search(r"\b(19|20)\d{2}\b", value or "")
    return int(match.group(0)) if match else None


def _clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 6)
