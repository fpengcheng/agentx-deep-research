"""Lightweight token estimation helpers for Phase 3 QA."""

from __future__ import annotations

import re


def estimate_text_tokens(text: str) -> int:
    chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = len(re.findall(r"[A-Za-z0-9_]+", text))
    other_chars = max(len(text) - chinese_chars - latin_words, 0)
    return max(1, int(chinese_chars * 1.5 + latin_words * 1.3 + other_chars * 0.3))
