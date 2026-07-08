"""Conservative text cleanup for evidence chunking."""

from __future__ import annotations

import re
from collections import Counter


class TextCleaner:
    """Remove obvious boilerplate while preserving citation-bearing text."""

    def clean(self, text: str) -> str:
        normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        lines = [" ".join(line.strip().split()) for line in normalized.splitlines()]
        repeated_short_lines = {
            line
            for line, count in Counter(line for line in lines if line).items()
            if count >= 4
            and len(line) < 120
            and self._looks_boilerplate(line)
            and not self._looks_citation_heavy(line)
        }

        output: list[str] = []
        blank = False
        for line in lines:
            if line in repeated_short_lines:
                continue
            if not line:
                if not blank:
                    output.append("")
                blank = True
                continue
            output.append(line)
            blank = False
        cleaned = "\n".join(output).strip()
        return re.sub(r"\n{3,}", "\n\n", cleaned)

    @staticmethod
    def _looks_citation_heavy(line: str) -> bool:
        lowered = line.lower()
        return bool(
            re.search(r"\b(doi|isbn|issn|http|https|arxiv)\b", lowered)
            or re.search(r"\b(19|20)\d{2}\b", line)
            or re.search(r"\d+\.\d+", line)
        )

    @staticmethod
    def _looks_boilerplate(line: str) -> bool:
        lowered = line.lower()
        return bool(
            re.search(
                r"\b("
                r"cookie|privacy|terms|subscribe|newsletter|sign in|log in|"
                r"all rights reserved|copyright|advertisement|menu|share this"
                r")\b",
                lowered,
            )
        )
