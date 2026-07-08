"""Academic paper structure extraction over normalized PDF blocks.

Inspired by mature academic-paper post-processing:
- extract title/authors/abstract from early PDF blocks
- keep abstract as a dedicated semantic block
- assign paper section paths before chunking
- mark references separately

This module operates on AgentX ``DocumentBlock`` objects and does not depend on
the external runtime package.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    build_parse_quality_report,
)
from open_deep_research.ingestion.html_parser import ParsedDocument
from open_deep_research.ingestion.title_resolver import TitleResolver

PAPER_STRUCTURE_VERSION = "agentx-paper-structure-v1"

_BEGIN_MARKER_RE = re.compile(
    r"^\s*(abstract|摘要|introduction|引言|keywords?|key words|关键词|background|背景|"
    r"contents|目录|前言|references?|bibliography|acknowledg(e)?ments?)\b",
    re.I,
)
_ABSTRACT_RE = re.compile(r"^\s*(abstract|摘要)\s*[:：.-]?\s*(.*)$", re.I | re.S)
_KEYWORDS_RE = re.compile(r"^\s*(keywords?|key words|关键词)\s*[:：.-]?\s*(.*)$", re.I | re.S)
_REFERENCES_RE = re.compile(r"^\s*(references?|bibliography|参考文献)\s*[:：]?\s*$", re.I)
_SECTION_RE = re.compile(
    r"^\s*(\d+(?:\.\d+){0,3}\.?\s+)?"
    r"(introduction|background|related work|methods?|methodology|materials and methods|"
    r"experiments?|experimental setup|results?|discussion|limitations?|conclusions?|"
    r"conclusion|appendix|acknowledg(e)?ments?|引言|背景|方法|实验|结果|讨论|结论)\b",
    re.I,
)
_DOI_RE = re.compile(r"\bdoi\s*[:：]?\s*10\.\d{4,9}/\S+", re.I)
_ARXIV_RE = re.compile(r"\barxiv\s*[:：]?\s*\d{4}\.\d{4,5}(?:v\d+)?\b", re.I)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")


@dataclass(frozen=True)
class PaperStructure:
    is_paper: bool
    title: str = ""
    authors: list[str] | None = None
    abstract: str = ""
    keywords: list[str] | None = None
    title_block_id: str | None = None
    abstract_block_id: str | None = None
    references_start_block_id: str | None = None
    detection_reasons: list[str] | None = None

    def to_metadata(self) -> dict[str, Any]:
        return {
            "paper_structure_version": PAPER_STRUCTURE_VERSION,
            "is_paper": self.is_paper,
            "title": self.title,
            "authors": list(self.authors or []),
            "abstract": self.abstract,
            "keywords": list(self.keywords or []),
            "title_block_id": self.title_block_id,
            "abstract_block_id": self.abstract_block_id,
            "references_start_block_id": self.references_start_block_id,
            "detection_reasons": list(self.detection_reasons or []),
        }


class PaperStructureExtractor:
    """Apply paper-specific structure metadata and block typing."""

    def __init__(self) -> None:
        self.title_resolver = TitleResolver()

    def apply(self, parsed: ParsedDocument) -> ParsedDocument:
        if not self._is_pdf(parsed) or not parsed.blocks:
            return parsed

        structure = self.extract(parsed)
        if not structure.is_paper:
            parsed.metadata["paper_structure_trace"] = structure.to_metadata()
            return parsed

        blocks = self._annotate_blocks(parsed.blocks, structure)
        parsed.blocks = blocks
        parsed.title = parsed.title or structure.title or None
        parsed.clean_text = "\n\n".join(block.text for block in blocks if block.text.strip()).strip()
        parsed.parse_quality = build_parse_quality_report(
            parser=PAPER_STRUCTURE_VERSION,
            blocks=blocks,
            warnings=list((parsed.parse_quality.warnings if parsed.parse_quality else []) or []),
        )
        parse_quality_payload = parsed.parse_quality.to_dict()
        parsed.metadata["parse_quality"] = parse_quality_payload
        parsed.metadata["structured_blocks"] = [block.to_dict() for block in blocks]
        parsed.metadata["paper_structure"] = structure.to_metadata()
        parsed.metadata["paper_structure_trace"] = {
            **structure.to_metadata(),
            "block_count": len(blocks),
            "abstract_dedicated": bool(structure.abstract_block_id),
            "references_marked": bool(structure.references_start_block_id),
        }
        pdf_trace = dict(parsed.metadata.get("pdf_parse_trace") or {})
        inspection = dict(pdf_trace.get("inspection") or parsed.metadata.get("pdf_inspection") or {})
        inspection.setdefault("likely_scientific_paper", True)
        pdf_trace["inspection"] = inspection
        parsed.metadata["pdf_parse_trace"] = pdf_trace
        return parsed

    def extract(self, parsed: ParsedDocument) -> PaperStructure:
        blocks = parsed.blocks
        text_sample = "\n".join(block.text for block in blocks[:80])
        lower_sample = text_sample.lower()
        reasons: list[str] = []

        pdf_trace = parsed.metadata.get("pdf_parse_trace") or {}
        inspection = pdf_trace.get("inspection") or parsed.metadata.get("pdf_inspection") or {}
        if isinstance(inspection, dict) and inspection.get("likely_scientific_paper"):
            reasons.append("pdf_inspection")
        if re.search(r"\babstract\b|摘要", lower_sample, re.I):
            reasons.append("abstract_marker")
        if re.search(r"\breferences?\b|参考文献", lower_sample, re.I):
            reasons.append("references_marker")
        if re.search(r"\bdoi\b|arxiv|journal|proceedings|conference", lower_sample, re.I):
            reasons.append("academic_marker")
        if _DOI_RE.search(text_sample) or _ARXIV_RE.search(text_sample):
            reasons.append("identifier_marker")

        title_index, title = self._extract_title(blocks)
        abstract_index, abstract = self._extract_abstract(blocks)
        if abstract_index is not None and not _is_abstract_body(abstract):
            recovered_abstract = self._recover_positioned_abstract(blocks, abstract_index)
            if recovered_abstract:
                abstract = recovered_abstract
        keywords = self._extract_keywords(blocks)
        references_index = self._find_references_start(blocks)
        authors = self._extract_authors(blocks, title_index, abstract_index)

        if title:
            reasons.append("title_candidate")
        if abstract:
            reasons.append("abstract_extracted")
        if references_index is not None:
            reasons.append("references_boundary")

        reason_set = set(reasons)
        is_paper = (
            ("pdf_inspection" in reason_set and "abstract_extracted" in reason_set)
            or ("abstract_extracted" in reason_set and "references_boundary" in reason_set)
            or ("identifier_marker" in reason_set and "abstract_marker" in reason_set)
            or ("abstract_extracted" in reason_set and "title_candidate" in reason_set)
            or (
                "abstract_extracted" in reason_set
                and "academic_marker" in reason_set
                and "title_candidate" in reason_set
            )
        )
        return PaperStructure(
            is_paper=is_paper,
            title=title if is_paper else "",
            authors=authors if is_paper else [],
            abstract=abstract if is_paper else "",
            keywords=keywords if is_paper else [],
            title_block_id=blocks[title_index].block_id if is_paper and title_index is not None else None,
            abstract_block_id=blocks[abstract_index].block_id if is_paper and abstract_index is not None else None,
            references_start_block_id=(
                blocks[references_index].block_id
                if is_paper and references_index is not None
                else None
            ),
            detection_reasons=sorted(set(reasons)),
        )

    def _annotate_blocks(
        self,
        blocks: list[DocumentBlock],
        structure: PaperStructure,
    ) -> list[DocumentBlock]:
        references_started = False
        current_path: list[str] = []
        title_resolutions = self.title_resolver.resolve(blocks)
        annotated: list[DocumentBlock] = []
        for block in blocks:
            text = _compact(block.text)
            metadata = {
                **block.metadata,
                "paper_structure_version": PAPER_STRUCTURE_VERSION,
                "paper.is_paper": True,
            }
            block_type = block.block_type
            layout_type = block.layout_type
            section_path = list(block.section_path)
            replacement_text = block.text

            if block.block_id == structure.title_block_id:
                block_type = BlockType.TITLE
                layout_type = LayoutType.TITLE
                section_path = [structure.title] if structure.title else []
                metadata["paper.role"] = "title"
            elif block.block_id == structure.abstract_block_id:
                block_type = BlockType.ABSTRACT
                layout_type = LayoutType.TEXT
                section_path = ["Abstract"]
                metadata["paper.role"] = "abstract"
                metadata["important_kwd"] = ["abstract", "summary", "summarize", "总结", "概括"]
                metadata["important_tks"] = "abstract summary summarize 总结 概括"
                if structure.abstract and not _is_abstract_body(text):
                    replacement_text = structure.abstract
                    metadata["paper.abstract_heading_text"] = text
            elif _KEYWORDS_RE.match(text):
                section_path = ["Keywords"]
                metadata["paper.role"] = "keywords"
            elif _REFERENCES_RE.match(text):
                references_started = True
                block_type = BlockType.HEADING
                layout_type = LayoutType.REFERENCE
                section_path = ["References"]
                current_path = ["References"]
                metadata["paper.role"] = "references_heading"
            elif references_started:
                block_type = BlockType.REFERENCE
                layout_type = LayoutType.REFERENCE
                section_path = ["References"]
                metadata["paper.role"] = "reference"
            else:
                heading = self._section_heading(block, title_resolutions.get(block.block_id))
                if heading:
                    block_type = BlockType.HEADING
                    layout_type = LayoutType.TITLE
                    current_path = [heading]
                    section_path = [heading]
                    metadata["paper.role"] = "section_heading"
                elif current_path and not section_path:
                    section_path = list(current_path)

            annotated.append(
                replace(
                    block,
                    block_type=block_type,
                    layout_type=layout_type,
                    text=replacement_text,
                    section_path=section_path,
                    metadata=metadata,
                )
            )
        return annotated

    @staticmethod
    def _is_pdf(parsed: ParsedDocument) -> bool:
        content_type = str(parsed.content_type or "").lower()
        selected_parser = str((parsed.metadata.get("pdf_parse_trace") or {}).get("selected_parser") or "").lower()
        return "pdf" in content_type or bool(selected_parser)

    @staticmethod
    def _extract_title(blocks: list[DocumentBlock]) -> tuple[int | None, str]:
        for index, block in enumerate(blocks[:32]):
            text = _compact(block.text)
            if not _looks_like_title_candidate(block, text):
                continue
            return index, text
        for index, block in enumerate(blocks[:12]):
            text = _compact(block.text)
            if 8 <= len(text) <= 220 and not _BEGIN_MARKER_RE.match(text) and not _EMAIL_RE.search(text):
                return index, text
        return None, ""

    @staticmethod
    def _extract_authors(
        blocks: list[DocumentBlock],
        title_index: int | None,
        abstract_index: int | None,
    ) -> list[str]:
        if title_index is None:
            return []
        end = abstract_index if abstract_index is not None else min(len(blocks), title_index + 6)
        authors: list[str] = []
        for block in blocks[title_index + 1 : end]:
            text = _compact(block.text)
            if not text or _BEGIN_MARKER_RE.match(text):
                break
            if len(text) > 320:
                continue
            if _EMAIL_RE.search(text) and len(text.split()) <= 3:
                continue
            if re.search(r"\b(university|institute|department|school|college|laboratory|lab)\b", text, re.I):
                if authors:
                    break
                continue
            authors.append(text)
            if len(authors) >= 3:
                break
        return authors

    @staticmethod
    def _extract_abstract(blocks: list[DocumentBlock]) -> tuple[int | None, str]:
        for index, block in enumerate(blocks[:80]):
            text = _compact(block.text)
            match = _ABSTRACT_RE.match(text)
            if not match:
                continue
            inline = _compact(match.group(2) or "")
            if _is_abstract_body(inline):
                return index, inline
            for next_index in range(index + 1, min(index + 4, len(blocks))):
                candidate = _compact(blocks[next_index].text)
                if _is_abstract_body(candidate):
                    return next_index, candidate
            return index, text
        return None, ""

    @staticmethod
    def _recover_positioned_abstract(blocks: list[DocumentBlock], abstract_index: int) -> str:
        abstract_position = _primary_position(blocks[abstract_index])
        if not abstract_position:
            return ""
        page_num, x0, x1, _top, bottom = abstract_position
        abstract_center = (x0 + x1) / 2.0
        recovered: list[str] = []
        for block in blocks[abstract_index + 1 : min(len(blocks), abstract_index + 80)]:
            text = _compact(block.text)
            if not text:
                continue
            if _KEYWORDS_RE.match(text):
                break
            if block.block_type in {BlockType.TABLE, BlockType.IMAGE, BlockType.EQUATION}:
                continue
            position = _primary_position(block)
            if not position:
                continue
            candidate_page, candidate_x0, candidate_x1, candidate_top, _candidate_bottom = position
            if candidate_page != page_num:
                break
            if candidate_top <= bottom:
                continue
            candidate_width = candidate_x1 - candidate_x0
            candidate_center = (candidate_x0 + candidate_x1) / 2.0
            if candidate_width > 360:
                continue
            if abs(candidate_center - abstract_center) > 160:
                continue
            if block.block_type == BlockType.HEADING and recovered:
                break
            if block.block_type == BlockType.HEADING:
                continue
            recovered.append(text)
            if len("".join(recovered)) >= 1200:
                break
        candidate = _compact("".join(recovered))
        return candidate if _is_abstract_body(candidate) else ""

    @staticmethod
    def _extract_keywords(blocks: list[DocumentBlock]) -> list[str]:
        for block in blocks[:100]:
            text = _compact(block.text)
            match = _KEYWORDS_RE.match(text)
            if not match:
                continue
            payload = match.group(2) or ""
            return [
                item.strip(" ;,，；")
                for item in re.split(r"[;,，；]", payload)
                if item.strip(" ;,，；")
            ][:20]
        return []

    @staticmethod
    def _find_references_start(blocks: list[DocumentBlock]) -> int | None:
        for index, block in enumerate(blocks):
            text = _compact(block.text)
            if _REFERENCES_RE.match(text):
                return index
        return None

    @staticmethod
    def _section_heading(block: DocumentBlock, resolution: Any) -> str | None:
        text = _compact(block.text)
        if not text or block.block_type in {BlockType.TABLE, BlockType.IMAGE, BlockType.EQUATION}:
            return None
        if _BEGIN_MARKER_RE.match(text) and len(text) <= 80:
            return TitleResolver.normalize_heading_text(text)
        if _SECTION_RE.match(text) and len(text) <= 180:
            return TitleResolver.normalize_heading_text(text)
        if resolution and getattr(resolution, "is_title", False):
            title = getattr(resolution, "normalized_title", None)
            if title and not _BEGIN_MARKER_RE.match(title) and len(title) <= 180:
                return title
        return None


def apply_paper_structure(parsed: ParsedDocument) -> ParsedDocument:
    """Apply default paper structure extraction to a parsed PDF document."""

    return PaperStructureExtractor().apply(parsed)


def _compact(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _looks_like_title_candidate(block: DocumentBlock, text: str) -> bool:
    if not text or len(text) < 8 or len(text) > 260:
        return False
    if _BEGIN_MARKER_RE.match(text) or _EMAIL_RE.search(text):
        return False
    if block.block_type == BlockType.TITLE or block.layout_type == LayoutType.TITLE:
        return True
    label = str(block.metadata.get("parser.layout_label") or "").lower()
    return "title" in label


def _is_abstract_body(text: str) -> bool:
    if not text:
        return False
    if len(text.split()) >= 20 or len(text) >= 120:
        return True
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return cjk_chars >= 50


def _primary_position(block: DocumentBlock) -> tuple[int, float, float, float, float] | None:
    if block.positions:
        position = block.positions[0]
        return (
            int(position.page_num),
            float(position.x0),
            float(position.x1),
            float(position.top),
            float(position.bottom),
        )
    if block.bbox:
        return (
            int(block.bbox.page_num),
            float(block.bbox.x0),
            float(block.bbox.x1),
            float(block.bbox.top),
            float(block.bbox.bottom),
        )
    return None
