"""Local retrieval tokenizer for field-aware sparse ranking.

This module is intentionally lightweight and AgentX-owned. It provides stable
token features for field-aware FTS and hybrid ranking while keeping dense
embeddings on natural language text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

TOKENIZER_VERSION = "agentx-retrieval-tokenizer-v1"

_TOKEN_RE = re.compile(
    r"https?://\S+"
    r"|doi:\s*10\.\d{4,9}/\S+"
    r"|arxiv:\s*\d{4}\.\d{4,5}(?:v\d+)?"
    r"|[A-Za-z][A-Za-z0-9._+-]*(?:-[A-Za-z0-9._+-]+)*"
    r"|\d+(?:[.,]\d+)*(?:%|[A-Za-z]+)?"
    r"|[\u4e00-\u9fff]+",
    re.I,
)


@dataclass(frozen=True)
class RetrievalTokens:
    """Tokenized text with coarse and fine-grained sparse retrieval features."""

    tokens: list[str] = field(default_factory=list)
    fine_tokens: list[str] = field(default_factory=list)


class AgentXRetrievalTokenizer:
    """Tokenizer for local sparse retrieval fields.

    It prefers predictable behavior over linguistically perfect segmentation:
    English/model identifiers are preserved, Chinese runs are retained as whole
    terms and expanded into bounded 2/3-grams, and numeric terms are kept for
    table/claim matching.
    """

    version = TOKENIZER_VERSION

    def __init__(self, *, max_ngrams_per_run: int = 48) -> None:
        self.max_ngrams_per_run = max(1, max_ngrams_per_run)

    def tokenize(self, text: str | None) -> RetrievalTokens:
        normalized = self.normalize(text)
        tokens: list[str] = []
        fine_tokens: list[str] = []
        seen_tokens: set[str] = set()
        seen_fine: set[str] = set()

        def add(target: list[str], seen: set[str], value: str) -> None:
            value = value.strip(" \t\r\n.,;:!?，。；：！？、()[]{}<>\"'“”‘’")
            if not value or value in seen:
                return
            seen.add(value)
            target.append(value)

        for match in _TOKEN_RE.finditer(normalized):
            token = match.group(0).strip().lower()
            if not token:
                continue
            if re.fullmatch(r"[\u4e00-\u9fff]+", token):
                add(tokens, seen_tokens, token)
                for gram in self._cjk_ngrams(token):
                    add(fine_tokens, seen_fine, gram)
            else:
                add(tokens, seen_tokens, token)
                add(fine_tokens, seen_fine, token)
        return RetrievalTokens(tokens=tokens, fine_tokens=fine_tokens)

    @staticmethod
    def normalize(text: str | None) -> str:
        value = unicodedata.normalize("NFKC", text or "")
        return re.sub(r"\s+", " ", value).strip()

    def _cjk_ngrams(self, token: str) -> list[str]:
        if len(token) <= 1:
            return [token]
        grams: list[str] = []
        for size in (2, 3):
            if len(token) < size:
                continue
            for index in range(len(token) - size + 1):
                grams.append(token[index : index + size])
                if len(grams) >= self.max_ngrams_per_run:
                    return grams
        return grams


def unique_tokens(values: list[str] | tuple[str, ...] | set[str]) -> list[str]:
    """Return stable unique non-empty tokens."""

    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        token = str(value or "").strip()
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result
