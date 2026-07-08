"""Verifier-side query normalization for claim binding retrieval."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class VerificationQuery:
    claim_id: str
    original_claim: str
    dense_query: str
    fts_query: str
    original_length: int
    dense_query_length: int
    fts_query_terms: list[str] = field(default_factory=list)
    was_truncated: bool = False
    strategy: str = "rule_based"
    reason: str | None = None
    metadata: dict = field(default_factory=dict)


class VerificationQueryBuilder:
    def __init__(
        self,
        dense_query_max_chars: int = 1200,
        max_sentences: int = 2,
        fts_max_terms: int = 24,
    ) -> None:
        self.dense_query_max_chars = dense_query_max_chars
        self.max_sentences = max_sentences
        self.fts_max_terms = fts_max_terms

    def build(self, claim: Any) -> VerificationQuery:
        claim_id = getattr(claim, "claim_id", None) or getattr(claim, "id", "")
        original = getattr(claim, "claim_text", None) or getattr(claim, "text", "") or ""

        normalized = self._normalize(original)
        cleaned = self._remove_noise(normalized)
        dense_query, was_truncated, reason = self._make_dense_query(cleaned)
        fts_terms = self._make_fts_terms(cleaned)
        fts_query = " ".join(fts_terms) or dense_query

        return VerificationQuery(
            claim_id=str(claim_id),
            original_claim=original,
            dense_query=dense_query,
            fts_query=fts_query,
            original_length=len(original),
            dense_query_length=len(dense_query),
            fts_query_terms=fts_terms,
            was_truncated=was_truncated,
            reason=reason,
            metadata={"cleaned_length": len(cleaned)},
        )

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    def _remove_noise(self, text: str) -> str:
        text = re.sub(r"\[\[cite:[^\]]+\]\]", " ", text)
        text = re.sub(r"\[(E\d+(?:\s*,\s*E\d+)*)\]", " ", text)
        text = re.sub(r"https?://\S+", " ", text)
        text = re.sub(r"\[[^\]]+\]\([^)]+\)", " ", text)
        text = re.sub(r"\bdoi:\s*\S+", " ", text, flags=re.I)
        text = re.sub(r"\barxiv:\s*\S+", " ", text, flags=re.I)
        return self._normalize(text)

    def _make_dense_query(self, text: str) -> tuple[str, bool, str | None]:
        if len(text) <= self.dense_query_max_chars:
            return text, False, None

        sentences = re.split(r"(?<=[。！？.!?])\s+", text)
        sentences = [sentence.strip() for sentence in sentences if sentence.strip()]
        candidate = " ".join(sentences[: self.max_sentences]).strip() or text
        if len(candidate) > self.dense_query_max_chars:
            candidate = candidate[: self.dense_query_max_chars].rsplit(" ", 1)[0].strip()
        return candidate, True, "claim_query_too_long"

    def _make_fts_terms(self, text: str) -> list[str]:
        tokens = re.findall(r"[A-Za-z0-9_\-]{3,}|[\u4e00-\u9fff]{2,}", text)
        seen: set[str] = set()
        terms: list[str] = []
        for token in tokens:
            key = token.lower()
            if key in seen:
                continue
            seen.add(key)
            terms.append(token)
            if len(terms) >= self.fts_max_terms:
                break
        return terms
