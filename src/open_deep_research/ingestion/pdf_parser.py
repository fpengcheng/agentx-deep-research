"""PDF parsing for full-text evidence ingestion."""

from __future__ import annotations

import base64
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean

import fitz

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    build_parse_quality_report,
    stable_block_id,
)
from open_deep_research.ingestion.html_parser import ParsedDocument


@dataclass
class PdfInspection:
    """Lightweight PDF layout and content signals for parser routing."""

    page_count: int
    text_chars_total: int
    avg_text_chars_per_page: float
    empty_page_ratio: float
    likely_scanned: bool
    likely_two_column: bool
    likely_scientific_paper: bool
    likely_table_rich: bool
    likely_reference_heavy: bool

    def to_dict(self) -> dict:
        return asdict(self)


class PDFParser:
    """Extract page-aware structured blocks from PDFs with PyMuPDF."""

    parser_version = "pdf-pymupdf-blocks-v1"

    def parse_file(
        self,
        pdf_path: str | Path,
        *,
        content_type: str | None = "application/pdf",
    ) -> ParsedDocument:
        path = Path(pdf_path)
        with fitz.open(path) as document:
            inspection = inspect_pdf_document(document)
            title = (document.metadata or {}).get("title") or None
            pdf_outlines = _extract_pdf_outlines(document)
            blocks = self._extract_blocks(document)

        warnings = []
        if inspection.likely_two_column:
            warnings.append("likely_two_column_reading_order_risk")
        if inspection.likely_scanned:
            warnings.append("likely_scanned_or_low_text_pdf")
        parse_quality = build_parse_quality_report(
            parser=self.parser_version,
            blocks=blocks,
            warnings=warnings,
        )
        clean_text = "\n\n".join(
            block.text
            for block in blocks
            if block.metadata.get("should_index", True)
        ).strip()
        metadata = {
            "pages": inspection.page_count,
            "page_lengths": [],
            "pdf_inspection": inspection.to_dict(),
            "pdf_outlines": pdf_outlines,
            "toc_entries": [
                {
                    "title": outline["title"],
                    "level": outline["level"],
                    "page_num": outline["page_num"],
                    "section_path": [outline["title"]],
                }
                for outline in pdf_outlines
            ],
            "pdf_parse_trace": {
                "inspection": inspection.to_dict(),
                "parser_attempts": [
                    {
                        "parser": "pymupdf_blocks",
                        "status": "success",
                        "quality_score": _quality_score(inspection, blocks),
                    }
                ],
                "selected_parser": "pymupdf_blocks",
                "block_count": len(blocks),
                "heading_count": len(
                    [block for block in blocks if block.block_type == BlockType.HEADING]
                ),
                "table_count": len(
                    [block for block in blocks if block.block_type == BlockType.TABLE]
                ),
                "reference_count": len(
                    [block for block in blocks if block.block_type == BlockType.REFERENCE]
                ),
                "warnings": warnings,
            },
            "structured_blocks": [block.to_dict() for block in blocks],
            "parse_quality": parse_quality.to_dict(),
            "low_content": len(clean_text) < 500,
        }
        return ParsedDocument(
            title=title,
            clean_text=clean_text,
            content_type=content_type,
            blocks=blocks,
            parse_quality=parse_quality,
            metadata=metadata,
        )

    def _extract_blocks(self, document: fitz.Document) -> list[DocumentBlock]:
        blocks: list[DocumentBlock] = []
        section_path: list[str] = []
        in_references = False
        char_cursor = 0
        for page_index, page in enumerate(document, start=1):
            page_width = float(page.rect.width)
            page_height = float(page.rect.height)
            page_text_block_count = 0
            for raw_block in page.get_text("blocks", sort=True):
                if len(raw_block) < 5:
                    continue
                x0, y0, x1, y1, text = raw_block[:5]
                normalized = _normalize_block_text(str(text))
                if not normalized:
                    continue
                page_text_block_count += 1
                block_type = _guess_pdf_block_type(normalized, in_references)
                if block_type == BlockType.HEADING:
                    heading_text = normalized.rstrip(":")
                    section_path = [heading_text]
                    if _is_references_heading(heading_text):
                        in_references = True
                elif _is_references_heading(normalized):
                    block_type = BlockType.HEADING
                    section_path = [normalized.rstrip(":")]
                    in_references = True
                if in_references and block_type == BlockType.PARAGRAPH:
                    block_type = BlockType.REFERENCE

                char_start = char_cursor
                char_end = char_start + len(normalized)
                char_cursor = char_end + 2
                blocks.append(
                    DocumentBlock(
                        block_id=stable_block_id(
                            prefix="PDF",
                            index=len(blocks),
                            block_type=block_type,
                            text=normalized,
                        ),
                        block_type=block_type,
                        text=normalized,
                        section_path=list(section_path),
                        page_num=page_index,
                        char_start=char_start,
                        char_end=char_end,
                        metadata={
                            "source_parser": "pymupdf_blocks",
                            "bbox": [float(x0), float(y0), float(x1), float(y1)],
                            "column": _column_label(float(x0), float(x1), page_width),
                            "is_header_footer_candidate": _is_header_footer_candidate(
                                float(y0),
                                float(y1),
                                page_height,
                                normalized,
                            ),
                            "should_index": True,
                            "should_cite": True,
                        },
                    )
                )
            if page_text_block_count == 0 and page.get_images(full=True):
                image_text = f"Image-only PDF page {page_index}. OCR text is unavailable in the fallback parser."
                char_start = char_cursor
                char_end = char_start + len(image_text)
                char_cursor = char_end + 2
                image_data_url = _page_data_url(page)
                blocks.append(
                    DocumentBlock(
                        block_id=stable_block_id(
                            prefix="PDFIMG",
                            index=len(blocks),
                            block_type=BlockType.IMAGE,
                            text=image_text,
                        ),
                        block_type=BlockType.IMAGE,
                        text=image_text,
                        section_path=list(section_path),
                        page_num=page_index,
                        char_start=char_start,
                        char_end=char_end,
                        layout_type=LayoutType.FIGURE,
                        image_ref=f"pdf-page-image://{page_index}",
                        parser_name=self.parser_version,
                        metadata={
                            "source_parser": "pymupdf_blocks",
                            "parser.source_page": page_index,
                            "parser.image_extraction_route": "pymupdf_page_render_fallback",
                            "bbox": [0.0, 0.0, page_width, page_height],
                            "media.data_url": image_data_url,
                            "media.mime_type": "image/png",
                            "image_data_url": image_data_url,
                            "image_mime_type": "image/png",
                            "should_index": True,
                            "should_cite": True,
                            "ocr_missing": True,
                        },
                    )
                )
        mark_repeating_headers_footers(blocks)
        return blocks


def inspect_pdf(pdf_path: str | Path) -> PdfInspection:
    """Inspect a PDF file without extracting full parser blocks."""

    with fitz.open(Path(pdf_path)) as document:
        return inspect_pdf_document(document)


def inspect_pdf_document(document: fitz.Document) -> PdfInspection:
    page_count = document.page_count
    text_lengths: list[int] = []
    x_centers: list[float] = []
    all_text_parts: list[str] = []
    for page in document:
        text = page.get_text("text", sort=True)
        all_text_parts.append(text)
        stripped_text = text.strip()
        text_lengths.append(len(stripped_text))
        page_width = float(page.rect.width)
        for raw_block in page.get_text("blocks", sort=True):
            if len(raw_block) < 5:
                continue
            x0, _y0, x1, _y1, block_text = raw_block[:5]
            if str(block_text).strip():
                x_centers.append(((float(x0) + float(x1)) / 2.0) / max(page_width, 1.0))

    text_chars_total = sum(text_lengths)
    empty_pages = len([length for length in text_lengths if length < 20])
    empty_page_ratio = empty_pages / page_count if page_count else 0.0
    combined_text = "\n".join(all_text_parts)
    lower_text = combined_text.lower()
    likely_scanned = text_chars_total < 500 or empty_page_ratio > 0.6
    likely_two_column = _likely_two_column(x_centers)
    likely_scientific_paper = _likely_scientific_paper(lower_text)
    likely_table_rich = _likely_table_rich(combined_text)
    likely_reference_heavy = _likely_reference_heavy(lower_text)
    return PdfInspection(
        page_count=page_count,
        text_chars_total=text_chars_total,
        avg_text_chars_per_page=(text_chars_total / page_count if page_count else 0.0),
        empty_page_ratio=empty_page_ratio,
        likely_scanned=likely_scanned,
        likely_two_column=likely_two_column,
        likely_scientific_paper=likely_scientific_paper,
        likely_table_rich=likely_table_rich,
        likely_reference_heavy=likely_reference_heavy,
    )


def mark_repeating_headers_footers(blocks: list[DocumentBlock]) -> None:
    """Mark repeated top/bottom short blocks as non-indexable header/footer content."""

    page_nums = {block.page_num for block in blocks if block.page_num is not None}
    if len(page_nums) < 2:
        return
    candidates = [
        block
        for block in blocks
        if block.metadata.get("is_header_footer_candidate")
        and len(block.text.split()) <= 12
    ]
    normalized_counts = Counter(_normalize_for_repetition(block.text) for block in candidates)
    threshold = max(2, int(len(page_nums) * 0.3))
    repeated = {
        text
        for text, count in normalized_counts.items()
        if text and count >= threshold
    }
    for block in candidates:
        if _normalize_for_repetition(block.text) in repeated:
            block.block_type = BlockType.HEADER_FOOTER
            block.metadata["should_index"] = False
            block.metadata["should_cite"] = False


def _normalize_block_text(text: str) -> str:
    lines = [" ".join(line.strip().split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _page_data_url(page: fitz.Page) -> str:
    pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
    encoded = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _normalize_for_repetition(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def _guess_pdf_block_type(text: str, in_references: bool) -> BlockType:
    stripped = text.strip()
    lowered = stripped.lower()
    if in_references:
        return BlockType.REFERENCE
    if lowered in {"abstract", "abstract:"} or stripped.rstrip("：:") == "摘要":
        return BlockType.ABSTRACT
    if _is_references_heading(stripped):
        return BlockType.HEADING
    if re.match(r"^(abstract|introduction|methods?|results?|discussion|conclusion)s?:?$", lowered):
        return BlockType.HEADING
    if re.match(r"^(\d+(?:\.\d+)*\s*)?(摘要|关键词|引言|背景|方法|实验|结果|讨论|结论|参考文献)[:：]?", stripped):
        return BlockType.HEADING
    if re.match(r"^(table|tab\.)\s+\d+", lowered):
        return BlockType.TABLE
    if re.match(r"^(figure|fig\.)\s+\d+", lowered):
        return BlockType.FIGURE_CAPTION
    if len(stripped) <= 90 and not stripped.endswith(".") and stripped.count(" ") <= 10:
        return BlockType.HEADING
    return BlockType.PARAGRAPH


def _is_references_heading(text: str) -> bool:
    stripped = text.strip().rstrip(":：")
    return stripped.lower() in {"references", "bibliography"} or stripped == "参考文献"


def _extract_pdf_outlines(document: fitz.Document) -> list[dict[str, int | str | None]]:
    """Extract lightweight PDF outline entries when the file provides a table of contents."""

    try:
        toc = document.get_toc(simple=True)
    except Exception:
        return []
    outlines: list[dict[str, int | str | None]] = []
    for item in toc:
        if len(item) < 3:
            continue
        level, title, page_num = item[:3]
        normalized_title = " ".join(str(title or "").split()).strip()
        if not normalized_title:
            continue
        outlines.append(
            {
                "level": int(level or 1),
                "title": normalized_title,
                "page_num": int(page_num) if page_num else None,
            }
        )
    return outlines


def _is_header_footer_candidate(y0: float, y1: float, page_height: float, text: str) -> bool:
    if len(text.split()) > 16:
        return False
    top_boundary = page_height * 0.10
    bottom_boundary = page_height * 0.90
    return y0 <= top_boundary or y1 >= bottom_boundary


def _column_label(x0: float, x1: float, page_width: float) -> str:
    center = ((x0 + x1) / 2.0) / max(page_width, 1.0)
    width_ratio = (x1 - x0) / max(page_width, 1.0)
    if width_ratio > 0.65:
        return "single"
    if center < 0.45:
        return "left"
    if center > 0.55:
        return "right"
    return "unknown"


def _likely_two_column(x_centers: list[float]) -> bool:
    if len(x_centers) < 8:
        return False
    left = len([center for center in x_centers if 0.08 <= center <= 0.46])
    middle = len([center for center in x_centers if 0.47 <= center <= 0.53])
    right = len([center for center in x_centers if 0.54 <= center <= 0.92])
    return left >= 3 and right >= 3 and middle <= max(2, int((left + right) * 0.25))


def _likely_scientific_paper(lower_text: str) -> bool:
    abstract_signal = "abstract" in lower_text or "摘要" in lower_text
    section_signals = sum(
        1
        for signal in [
            "abstract",
            "introduction",
            "methods",
            "results",
            "discussion",
            "conclusion",
            "references",
            "摘要",
            "关键词",
            "引言",
            "背景",
            "方法",
            "实验",
            "结果",
            "讨论",
            "结论",
            "参考文献",
        ]
        if signal in lower_text
    )
    identifier_signal = bool(re.search(r"\b(doi|arxiv|pmid|journal)\b", lower_text))
    return section_signals >= 3 or identifier_signal or (abstract_signal and section_signals >= 2)


def _likely_table_rich(text: str) -> bool:
    return len(re.findall(r"\b(Table|TABLE|Tab\.)\s+\d+", text)) >= 2


def _likely_reference_heavy(lower_text: str) -> bool:
    match = re.search(r"\breferences\b|参考文献", lower_text)
    if not match:
        return False
    tail_ratio = (len(lower_text) - match.start()) / max(len(lower_text), 1)
    citation_lines = len(re.findall(r"\b(19|20)\d{2}\b", lower_text[match.start() :]))
    return tail_ratio >= 0.2 or citation_lines >= 8


def _quality_score(inspection: PdfInspection, blocks: list[DocumentBlock]) -> float:
    if not blocks:
        return 0.0
    penalties = []
    if inspection.likely_scanned:
        penalties.append(0.4)
    if inspection.likely_two_column:
        penalties.append(0.1)
    avg_block_chars = mean([len(block.text) for block in blocks])
    if avg_block_chars < 20:
        penalties.append(0.1)
    return max(0.0, min(1.0, 1.0 - sum(penalties)))
