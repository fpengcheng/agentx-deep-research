"""Title level resolution for adaptive document chunking.

Adapted from the vendored DeepDoc runtime. See vendor NOTICE for attribution.
Modifications: pure AgentX helper over DocumentBlock without external runtime imports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
)

BODY_LEVEL = 999

DEFAULT_LEVEL_GROUPS: tuple[tuple[str, ...], ...] = (
    (
        r"^\s*#{1}\s+\S+",
        r"^\s*#{2}\s+\S+",
        r"^\s*#{3}\s+\S+",
        r"^\s*#{4,6}\s+\S+",
    ),
    (
        r"^\s*\d+\s+[^\d\s].{0,160}$",
        r"^\s*\d+\.\d+\s+\S.{0,160}$",
        r"^\s*\d+\.\d+\.\d+\s+\S.{0,160}$",
        r"^\s*\d+\.\d+\.\d+\.\d+\s+\S.{0,160}$",
    ),
    (
        r"^\s*\d+\.\s+\S.{0,160}$",
        r"^\s*\d+\.\d+\.\s+\S.{0,160}$",
        r"^\s*\d+\.\d+\.\d+\.\s+\S.{0,160}$",
    ),
    (
        r"^\s*第[一二三四五六七八九十\d]+章\s*\S{0,160}$",
        r"^\s*第[一二三四五六七八九十\d]+节\s*\S{0,160}$",
        r"^\s*第[一二三四五六七八九十\d]+部分\s*\S{0,160}$",
    ),
)


@dataclass(frozen=True)
class TitleResolution:
    block_id: str
    level: int
    source: str
    normalized_title: str | None = None

    @property
    def is_title(self) -> bool:
        return self.level < BODY_LEVEL and bool(self.normalized_title)


class TitleResolver:
    """Resolve heading levels using explicit paths, regex families, then layout fallback."""

    def __init__(self, level_groups: tuple[tuple[str, ...], ...] = DEFAULT_LEVEL_GROUPS) -> None:
        self.level_groups = level_groups

    def resolve(self, blocks: list[DocumentBlock]) -> dict[str, TitleResolution]:
        selected_group = self.select_level_group([block.text for block in blocks])
        fallback_level = len(selected_group) + 1 if selected_group else 1
        resolved: dict[str, TitleResolution] = {}
        for block in blocks:
            text = (block.text or "").strip()
            if not text:
                resolved[block.block_id] = TitleResolution(block.block_id, BODY_LEVEL, "empty")
                continue
            explicit_level = self._explicit_block_level(block)
            if explicit_level is not None:
                resolved[block.block_id] = TitleResolution(
                    block.block_id,
                    explicit_level,
                    "parser_block_type",
                    self.normalize_heading_text(text),
                )
                continue
            regex_level = self.match_regex_level(text, selected_group)
            if regex_level is not None:
                resolved[block.block_id] = TitleResolution(
                    block.block_id,
                    regex_level,
                    "regex_frequency",
                    self.normalize_heading_text(text),
                )
                continue
            layout_level = self.match_layout_level(text, block.layout_type.value, fallback_level)
            if layout_level < BODY_LEVEL:
                resolved[block.block_id] = TitleResolution(
                    block.block_id,
                    layout_level,
                    "layout_fallback",
                    self.normalize_heading_text(text),
                )
                continue
            resolved[block.block_id] = TitleResolution(block.block_id, BODY_LEVEL, "body")
        return resolved

    def select_level_group(self, lines: list[str]) -> tuple[str, ...]:
        hits = [0] * len(self.level_groups)
        for index, group in enumerate(self.level_groups):
            for line in lines:
                stripped = (line or "").strip()
                if not stripped:
                    continue
                if any(re.match(pattern, stripped) and not _looks_like_bullet(stripped) for pattern in group):
                    hits[index] += 1
        best_index = -1
        best_hits = 0
        for index, hit_count in enumerate(hits):
            if hit_count > best_hits:
                best_index = index
                best_hits = hit_count
        return self.level_groups[best_index] if best_index >= 0 else ()

    @staticmethod
    def match_regex_level(text: str, level_group: tuple[str, ...]) -> int | None:
        stripped = text.strip()
        for level, pattern in enumerate(level_group, start=1):
            if re.match(pattern, stripped) and not _looks_like_bullet(stripped):
                return level
        return None

    @staticmethod
    def match_layout_level(text: str, layout: str, fallback_level: int) -> int:
        if re.search(r"(section|title|head)", layout or "", re.I) and not _looks_like_body_title_noise(text):
            return max(1, fallback_level)
        return BODY_LEVEL

    @staticmethod
    def normalize_heading_text(text: str) -> str:
        stripped = text.strip()
        stripped = re.sub(r"^\s*#{1,6}\s+", "", stripped)
        stripped = re.sub(r"^\s*((?:\d+\.)+\d*|\d+)\.?\s+", "", stripped)
        return stripped.strip(" :：") or text.strip()

    @staticmethod
    def _explicit_block_level(block: DocumentBlock) -> int | None:
        text = (block.text or "").strip()
        if block.block_type in {BlockType.TITLE, BlockType.HEADING, BlockType.ABSTRACT}:
            if text.startswith("#"):
                return min(len(text) - len(text.lstrip("#")), 6)
            heading_level = block.metadata.get("heading_level")
            if isinstance(heading_level, int) and heading_level > 0:
                return min(heading_level, 6)
            return 1
        if block.layout_type == LayoutType.TITLE:
            return 1
        return None


def _looks_like_bullet(text: str) -> bool:
    return bool(re.match(r"^\s*[-*+•]\s+", text))


def _looks_like_body_title_noise(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped:
        return True
    if len(stripped) > 180 or "\n" in stripped:
        return True
    if stripped.endswith(".") and len(stripped.split()) > 8:
        return True
    return False
