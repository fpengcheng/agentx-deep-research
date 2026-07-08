"""Block-level strong cleaning for parsed evidence documents."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
)


@dataclass
class CleaningDecision:
    block_id: str
    action: str
    reason: str
    confidence: float = 1.0
    text_preview: str = ""

    def to_dict(self) -> dict:
        return {
            "block_id": self.block_id,
            "action": self.action,
            "reason": self.reason,
            "confidence": self.confidence,
            "text_preview": self.text_preview,
        }


@dataclass
class BlockCleaningResult:
    blocks: list[DocumentBlock]
    decisions: list[CleaningDecision] = field(default_factory=list)
    mode: str = "strong"

    def trace(self) -> dict:
        return {
            "mode": self.mode,
            "input_block_count": len(self.blocks) + len(
                [decision for decision in self.decisions if decision.action == "remove"]
            ),
            "output_block_count": len(self.blocks),
            "decision_count": len(self.decisions),
            "decisions": [decision.to_dict() for decision in self.decisions],
        }


class BlockCleaningPipeline:
    """Strong parser-block cleaning inspired by the parser utilities."""

    def __init__(self, mode: str = "strong") -> None:
        self.mode = (mode or "strong").strip().lower()

    def clean_blocks(self, blocks: list[DocumentBlock]) -> BlockCleaningResult:
        if self.mode not in {"strong", "conservative"}:
            raise ValueError(f"Unsupported block cleaning mode: {self.mode}")
        if self.mode == "conservative":
            return self._clean_blocks_conservatively(blocks)

        repeated_boilerplate = self._repeated_boilerplate(blocks)
        decisions: list[CleaningDecision] = []
        cleaned: list[DocumentBlock] = []
        in_toc = False

        for block in blocks:
            text = self._normalize_text(block.text)
            if not text:
                decisions.append(self._decision(block, "remove", "empty_block"))
                continue

            if self._is_garbled(text) or block.is_garbled:
                decisions.append(self._decision(block, "remove", "garbled_text", 0.9))
                continue

            if self._is_toc_heading(text):
                in_toc = True
                decisions.append(self._decision(block, "remove", "toc_heading", 0.95))
                continue
            if in_toc and self._looks_like_toc_entry(text):
                decisions.append(self._decision(block, "remove", "toc_entry", 0.85))
                continue
            if in_toc and not self._looks_like_toc_entry(text):
                in_toc = False

            if self._is_header_footer(block, text):
                decisions.append(self._decision(block, "remove", "header_footer", 0.9))
                continue

            if self._is_parser_boilerplate(block, text):
                decisions.append(self._decision(block, "remove", "parser_boilerplate_candidate", 0.8))
                continue

            if text in repeated_boilerplate and not self._looks_citation_heavy(text):
                decisions.append(self._decision(block, "remove", "repeated_boilerplate", 0.8))
                continue

            metadata = dict(block.metadata)
            if block.block_type == BlockType.REFERENCE:
                metadata.setdefault("should_index", False)
                metadata.setdefault("should_cite", False)
                decisions.append(self._decision(block, "mark", "reference_block", 0.75))
            cleaned.append(replace(block, text=text, metadata=metadata))

        return BlockCleaningResult(blocks=cleaned, decisions=decisions, mode=self.mode)

    def _clean_blocks_conservatively(self, blocks: list[DocumentBlock]) -> BlockCleaningResult:
        decisions: list[CleaningDecision] = []
        cleaned: list[DocumentBlock] = []
        for block in blocks:
            text = self._normalize_text(block.text)
            if not text:
                decisions.append(self._decision(block, "remove", "empty_block"))
                continue
            metadata = dict(block.metadata)
            if block.block_type == BlockType.REFERENCE:
                metadata.setdefault("should_index", False)
                metadata.setdefault("should_cite", False)
                decisions.append(self._decision(block, "mark", "reference_block", 0.75))
            cleaned.append(replace(block, text=text, metadata=metadata))
        return BlockCleaningResult(blocks=cleaned, decisions=decisions, mode=self.mode)

    @staticmethod
    def _normalize_text(text: str) -> str:
        normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        lines = [" ".join(line.strip().split()) for line in normalized.splitlines()]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    @staticmethod
    def _is_toc_heading(text: str) -> bool:
        normalized = text.strip().lower().strip(":：")
        return normalized in {
            "contents",
            "table of contents",
            "目录",
            "目次",
        }

    @staticmethod
    def _looks_like_toc_entry(text: str) -> bool:
        if len(text) > 220:
            return False
        return bool(
            re.search(r"\.{2,}\s*\d+\s*$", text)
            or re.search(r"\s+\d+\s*$", text)
            or re.match(r"^(?:\d+\.)+\s+\S.{0,120}\s+\d+\s*$", text)
            or re.match(r"^第[一二三四五六七八九十\d]+[章节部分].{0,80}\s+\d+\s*$", text)
        )

    @staticmethod
    def _is_header_footer(block: DocumentBlock, text: str) -> bool:
        if block.block_type == BlockType.HEADER_FOOTER:
            return True
        if block.layout_type in {LayoutType.HEADER, LayoutType.FOOTER}:
            return True
        if block.metadata.get("is_header_footer_candidate") and len(text) < 180:
            return True
        return False

    @classmethod
    def _is_parser_boilerplate(cls, block: DocumentBlock, text: str) -> bool:
        if not block.metadata.get("boilerplate_candidate"):
            return False
        if cls._looks_citation_heavy(text):
            return False
        if block.block_type in {BlockType.TABLE, BlockType.IMAGE, BlockType.CODE}:
            return False
        return len(text) < 500 or cls._looks_boilerplate(text)

    @staticmethod
    def _is_garbled(text: str) -> bool:
        if not text:
            return False
        cid_count = len(re.findall(r"\(cid:\d+\)", text, flags=re.IGNORECASE))
        replacement_count = text.count("\ufffd")
        private_use_count = len(re.findall(r"[\ue000-\uf8ff]", text))
        control_count = len(re.findall(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text))
        bad_count = cid_count + replacement_count + private_use_count + control_count
        return bad_count >= 3 or bad_count / max(len(text), 1) > 0.05

    @classmethod
    def _repeated_boilerplate(cls, blocks: list[DocumentBlock]) -> set[str]:
        lines = [cls._normalize_text(block.text) for block in blocks]
        return {
            line
            for line, count in Counter(line for line in lines if line).items()
            if count >= 3 and len(line) < 160 and cls._looks_boilerplate(line)
        }

    @staticmethod
    def _looks_boilerplate(text: str) -> bool:
        lowered = text.lower()
        return bool(
            re.search(
                r"\b("
                r"cookie|privacy|terms|subscribe|newsletter|sign in|log in|"
                r"all rights reserved|copyright|advertisement|menu|share this"
                r")\b",
                lowered,
            )
        )

    @staticmethod
    def _looks_citation_heavy(text: str) -> bool:
        lowered = text.lower()
        return bool(
            re.search(r"\b(doi|isbn|issn|http|https|arxiv)\b", lowered)
            or re.search(r"\b(19|20)\d{2}\b", text)
            or re.search(r"\d+\.\d+", text)
        )

    @staticmethod
    def _decision(
        block: DocumentBlock,
        action: str,
        reason: str,
        confidence: float = 1.0,
    ) -> CleaningDecision:
        return CleaningDecision(
            block_id=block.block_id,
            action=action,
            reason=reason,
            confidence=confidence,
            text_preview=(block.text or "").strip()[:180],
        )
