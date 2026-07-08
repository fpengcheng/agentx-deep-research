"""DOCX parser that emits AgentX structural document blocks."""

from __future__ import annotations

import base64
import re
from collections import Counter
from dataclasses import dataclass

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    TableBlock,
    build_parse_quality_report,
    stable_block_id,
)
from open_deep_research.ingestion.html_parser import ParsedDocument


class DOCXParser:
    parser_version = "agentx-docx-v1"

    def parse_file(
        self,
        path: str,
        *,
        content_type: str | None = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ) -> ParsedDocument:
        try:
            import docx
        except Exception as exc:  # pragma: no cover - dependency error path
            raise RuntimeError("python-docx is required for DOCX ingestion") from exc

        document = docx.Document(path)
        header_footer_texts = _extract_header_footer_texts(document)
        blocks: list[DocumentBlock] = []
        section_path: list[str] = []
        cursor = 0
        page_num = 1

        for element_type, element in _iter_body_elements(document):
            if element_type == "paragraph":
                paragraph = element
                paragraph_page = page_num
                text, page_breaks = _paragraph_text_and_breaks(paragraph)
                style_name = str(getattr(paragraph.style, "name", "") or "")

                if text:
                    block_type = (
                        BlockType.HEADING
                        if style_name.lower().startswith("heading")
                        else BlockType.PARAGRAPH
                    )
                    layout_type = LayoutType.TITLE if block_type == BlockType.HEADING else LayoutType.TEXT
                    if block_type == BlockType.HEADING:
                        level = _heading_level(style_name)
                        section_path = section_path[: max(0, level - 1)]
                        section_path.append(text)
                    char_start = cursor
                    char_end = char_start + len(text)
                    blocks.append(
                        DocumentBlock(
                            block_id=stable_block_id(
                                prefix="DOCX",
                                index=len(blocks),
                                block_type=block_type,
                                text=text,
                            ),
                            block_type=block_type,
                            text=text,
                            section_path=list(section_path),
                            page_num=paragraph_page,
                            char_start=char_start,
                            char_end=char_end,
                            layout_type=layout_type,
                            parser_name=self.parser_version,
                            metadata={
                                "parser.source_page": paragraph_page,
                                "parser.style_name": style_name,
                                "style": style_name,
                                "is_header_footer_candidate": text in header_footer_texts,
                                "docx.page_break_count_after_paragraph": page_breaks,
                                "should_index": True,
                                "should_cite": True,
                            },
                        )
                    )
                    cursor = char_end + 2

                for image_index, image in enumerate(_extract_paragraph_images(document, paragraph)):
                    image_text = (
                        f"Embedded image in section {' > '.join(section_path)}"
                        if section_path
                        else "Embedded image"
                    )
                    char_start = cursor
                    char_end = char_start + len(image_text)
                    blocks.append(
                        DocumentBlock(
                            block_id=stable_block_id(
                                prefix="DOCXIMG",
                                index=len(blocks),
                                block_type=BlockType.IMAGE,
                                text=image_text,
                            ),
                            block_type=BlockType.IMAGE,
                            text=image_text,
                            section_path=list(section_path),
                            page_num=paragraph_page,
                            char_start=char_start,
                            char_end=char_end,
                            layout_type=LayoutType.FIGURE,
                            image_ref=f"docx-image://{len(blocks)}",
                            parser_name=self.parser_version,
                            metadata={
                                "parser.source_page": paragraph_page,
                                "parser.image_extraction_route": "docx_relationship_part",
                                "media.data_url": image.data_url,
                                "media.mime_type": image.content_type,
                                "image_data_url": image.data_url,
                                "image_mime_type": image.content_type,
                                "relationship_id": image.relationship_id,
                                "paragraph_image_index": image_index,
                                "should_index": True,
                                "should_cite": True,
                            },
                        )
                    )
                    cursor = char_end + 2

                page_num += page_breaks
                continue

            table = element
            rows = _table_rows(table)
            if not rows:
                continue
            table_model = _compose_table(rows)
            text = "\n".join(table_model.lines).strip()
            char_start = cursor
            char_end = char_start + len(text)
            blocks.append(
                DocumentBlock(
                    block_id=stable_block_id(
                        prefix="DOCX",
                        index=len(blocks),
                        block_type=BlockType.TABLE,
                        text=text,
                    ),
                    block_type=BlockType.TABLE,
                    text=text,
                    section_path=list(section_path),
                    page_num=page_num,
                    char_start=char_start,
                    char_end=char_end,
                    layout_type=LayoutType.TABLE,
                    table=TableBlock(
                        markdown=_markdown_table(table_model.columns, table_model.body_rows),
                        caption=section_path[-1] if section_path else None,
                        header_rows=table_model.header_rows,
                        rows=table_model.body_rows,
                        columns=table_model.columns,
                        has_colspan=table_model.has_merged_cells,
                        has_rowspan=table_model.has_merged_cells,
                        row_start=1,
                        row_end=len(rows),
                        col_start=1,
                        col_end=max((len(row) for row in rows), default=0),
                        quality_flags=table_model.quality_flags,
                    ),
                    parser_name=self.parser_version,
                    metadata={
                        "parser.source_page": page_num,
                        "table.row_count": len(table_model.body_rows),
                        "table.column_count": len(table_model.columns),
                        "table.header_row_count": len(table_model.header_rows),
                        "table.has_merged_cells": table_model.has_merged_cells,
                        "docx.table_header_strategy": table_model.header_strategy,
                        "docx.body_order_index": len(blocks),
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            )
            cursor = char_end + 2

        parse_quality = build_parse_quality_report(parser=self.parser_version, blocks=blocks)
        clean_text = "\n\n".join(block.text for block in blocks).strip()
        return ParsedDocument(
            title=section_path[0] if section_path else None,
            clean_text=clean_text,
            content_type=content_type,
            blocks=blocks,
            parse_quality=parse_quality,
            metadata={
                "low_content": len(clean_text) < 500,
                "structured_blocks": [block.to_dict() for block in blocks],
                "parse_quality": parse_quality.to_dict(),
                "docx_parse_trace": {
                    "parser": self.parser_version,
                    "block_count": len(blocks),
                    "table_count": len([block for block in blocks if block.block_type == BlockType.TABLE]),
                    "image_count": len([block for block in blocks if block.block_type == BlockType.IMAGE]),
                    "header_footer_candidate_count": len(header_footer_texts),
                },
            },
        )


@dataclass
class _ExtractedImage:
    data_url: str
    content_type: str
    relationship_id: str


@dataclass
class _ComposedTable:
    lines: list[str]
    header_rows: list[list[str]]
    body_rows: list[list[str]]
    columns: list[str]
    has_merged_cells: bool
    header_strategy: str
    quality_flags: list[str]


def _iter_body_elements(document):
    """Yield top-level paragraphs and tables in DOCX body order."""

    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in document.element.body.iterchildren():
        tag = str(child.tag)
        if tag.endswith("}p"):
            yield "paragraph", Paragraph(child, document)
        elif tag.endswith("}tbl"):
            yield "table", Table(child, document)


def _paragraph_text_and_breaks(paragraph) -> tuple[str, int]:
    runs: list[str] = []
    page_breaks = 0
    for run in paragraph.runs:
        if run.text:
            runs.append(run.text)
        page_breaks += run._element.xml.count("lastRenderedPageBreak")
        page_breaks += run._element.xml.count('w:type="page"')
    text = " ".join("".join(runs).split()).strip()
    if not text:
        text = " ".join((paragraph.text or "").split()).strip()
    return text, page_breaks


def _extract_paragraph_images(document, paragraph) -> list[_ExtractedImage]:
    """Extract DOCX images from paragraph relationships.

    Adapted from the vendored DeepDoc runtime. See vendor NOTICE for attribution.
    Modifications: returns JSON-serializable data URLs for AgentX media artifact materialization.
    """

    images = []
    try:
        relationship_ids = paragraph._element.xpath(".//a:blip/@r:embed")
    except Exception:
        relationship_ids = []
    for relationship_id in relationship_ids:
        try:
            related_part = document.part.related_parts[relationship_id]
        except Exception:
            continue
        image_blob = None
        try:
            image = related_part.image
            if image is not None:
                image_blob = image.blob
        except Exception:
            image_blob = getattr(related_part, "blob", None)
        if not image_blob:
            continue
        content_type = str(getattr(related_part, "content_type", "") or "image/png")
        encoded = base64.b64encode(image_blob).decode("ascii")
        images.append(
            _ExtractedImage(
                data_url=f"data:{content_type};base64,{encoded}",
                content_type=content_type,
                relationship_id=str(relationship_id),
            )
        )
    return images


def _table_rows(table) -> list[list[str]]:
    rows = [[" ".join(cell.text.split()).strip() for cell in row.cells] for row in table.rows]
    return [row for row in rows if any(row)]


def _compose_table(rows: list[list[str]]) -> _ComposedTable:
    """Compose DOCX table text with parser-style dynamic header inference."""

    if not rows:
        return _ComposedTable([], [], [], False, "empty", [])

    max_width = max(len(row) for row in rows)
    normalized_rows = [row + [""] * (max_width - len(row)) for row in rows]
    has_merged_cells = any(len(set(row)) < len([cell for cell in row if cell]) for row in normalized_rows)
    body_type = _dominant_row_type(normalized_rows[1:] or normalized_rows)
    header_indices = [0]
    header_strategy = "first_row"
    if body_type == "numeric":
        header_indices = [
            index
            for index, row in enumerate(normalized_rows)
            if _dominant_cell_type(row) != body_type
        ]
        if header_indices:
            header_strategy = "dynamic_non_numeric_rows"
        else:
            header_indices = [0]

    body_rows = [row for index, row in enumerate(normalized_rows) if index not in set(header_indices)]
    header_rows = [normalized_rows[index] for index in header_indices]
    columns = _columns_for_table(header_rows, max_width)
    lines = []
    for row_index, row in enumerate(body_rows or normalized_rows):
        values = []
        for col_index, cell in enumerate(row):
            if not cell:
                continue
            header = columns[col_index] if col_index < len(columns) else ""
            values.append(f"{header}: {cell}" if header else cell)
        if values:
            lines.append("; ".join(values))
        elif row_index == 0:
            lines.append("; ".join(cell for cell in row if cell))
    quality_flags = []
    if has_merged_cells:
        quality_flags.append("possible_merged_or_duplicate_cells")
    if len(header_rows) > 1:
        quality_flags.append("multi_row_header")
    return _ComposedTable(
        lines=lines,
        header_rows=header_rows,
        body_rows=body_rows,
        columns=columns,
        has_merged_cells=has_merged_cells,
        header_strategy=header_strategy,
        quality_flags=quality_flags,
    )


def _dominant_row_type(rows: list[list[str]]) -> str:
    counter = Counter(_dominant_cell_type(row) for row in rows if any(row))
    if not counter:
        return "text"
    return counter.most_common(1)[0][0]


def _dominant_cell_type(row: list[str]) -> str:
    counter = Counter(_cell_type(cell) for cell in row if cell)
    if not counter:
        return "empty"
    return counter.most_common(1)[0][0]


def _cell_type(value: str) -> str:
    value = str(value).strip()
    if not value:
        return "empty"
    if re.match(r"^[0-9.,+%/ ￥$<>（）()' -]+$", value):
        return "numeric"
    if re.match(r"^(20|19)[0-9]{2}([年/-][0-9]{1,2})?([月/-][0-9]{1,2}日?)?$", value):
        return "date"
    if len(value.split()) > 8:
        return "long_text"
    return "text"


def _columns_for_table(header_rows: list[list[str]], width: int) -> list[str]:
    columns = []
    for col_index in range(width):
        parts = []
        for row in header_rows:
            if col_index < len(row):
                value = row[col_index].strip()
                if value and value not in parts:
                    parts.append(value)
        columns.append(", ".join(parts))
    return columns


def _markdown_table(header: list[str], rows: list[list[str]]) -> str:
    if not header:
        return ""
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in rows:
        padded = [row[index] if index < len(row) else "" for index in range(len(header))]
        lines.append("| " + " | ".join(padded) + " |")
    return "\n".join(lines)


def _heading_level(style_name: str) -> int:
    tail = style_name.lower().replace("heading", "").strip()
    try:
        return max(1, min(6, int(tail)))
    except ValueError:
        return 1


def _extract_header_footer_texts(document) -> set[str]:
    """Extract DOCX header/footer strings for block-level cleaning.

    Adapted from the vendored DeepDoc runtime. See vendor NOTICE for attribution.
    Modifications: returns normalized exact-match strings for AgentX cleaning trace.
    """

    texts: set[str] = set()
    for section in document.sections:
        for container in (section.header, section.footer):
            for paragraph in container.paragraphs:
                text = " ".join((paragraph.text or "").split()).strip()
                if text:
                    texts.add(text)
            for table in container.tables:
                for row in table.rows:
                    for cell in row.cells:
                        text = " ".join((cell.text or "").split()).strip()
                        if text:
                            texts.add(text)
    return texts
