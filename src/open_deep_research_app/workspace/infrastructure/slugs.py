"""Slug helpers for workspace identity."""

from __future__ import annotations

import re
import unicodedata

_NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode(
        "ascii", "ignore"
    ).decode("ascii")
    slug = _NON_ALNUM_PATTERN.sub("-", normalized.lower()).strip("-")
    return slug or "workspace"

