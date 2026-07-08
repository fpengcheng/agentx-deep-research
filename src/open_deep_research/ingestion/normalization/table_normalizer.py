"""Table normalization helpers for parser and VLM table outputs."""

from __future__ import annotations

import re
from dataclasses import replace

from bs4 import BeautifulSoup

from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, TableBlock
from open_deep_research.ingestion.normalization.schemas import NormalizedVisualPayload


class TableNormalizer:
    """Normalize table payloads into rows/columns/header rows."""

    def normalize_block(self, block: DocumentBlock) -> tuple[DocumentBlock, dict]:
        if block.block_type != BlockType.TABLE and not self._has_visual_table(block):
            return block, {"status": "skipped", "reason": "not_table"}

        table = block.table or TableBlock()
        visual = NormalizedVisualPayload.from_metadata(block.metadata)
        source = self._table_source(table)
        warnings: list[str] = []

        markdown = table.markdown
        html = table.html
        if (not markdown or not self._has_rows(table)) and visual and visual.markdown_table:
            markdown = visual.markdown_table
            if source == "unknown":
                source = "vlm"
            elif source != "vlm":
                warnings.append("vlm_markdown_used_to_fill_missing_structure")

        rows = list(table.rows or [])
        columns = list(table.columns or [])
        header_rows = list(table.header_rows or [])

        parsed_rows: list[list[str]] = []
        if markdown and not rows:
            parsed_rows = parse_markdown_table(markdown)
        if html and not rows and not parsed_rows:
            parsed_rows = parse_html_table(html)
            source = source if source != "unknown" else "html"

        if parsed_rows:
            if not columns:
                columns = parsed_rows[0]
            if not header_rows:
                header_rows = [parsed_rows[0]]
            rows = parsed_rows[1:] if len(parsed_rows) > 1 else []

        if rows and columns:
            expected = len(columns)
            if any(len(row) != expected for row in rows):
                warnings.append("inconsistent_column_count")

        normalized_table = replace(
            table,
            html=html,
            markdown=markdown,
            columns=columns,
            header_rows=header_rows,
            rows=rows,
            quality_flags=[*list(table.quality_flags or []), *warnings],
        )
        metadata = {
            **block.metadata,
            "table.normalized": True,
            "table.source": source,
            "table.confidence": self._confidence(normalized_table, visual),
            "table.rows": rows,
            "table.columns": columns,
            "table.header_rows": header_rows,
            "table.warning_codes": warnings,
        }
        if normalized_table.caption:
            metadata.setdefault("caption.text", normalized_table.caption)
            metadata.setdefault("caption.relation", "table_caption")

        return replace(block, table=normalized_table, metadata=metadata), {
            "status": "normalized",
            "source": source,
            "row_count": len(rows),
            "column_count": len(columns),
            "warnings": warnings,
        }

    @staticmethod
    def _has_visual_table(block: DocumentBlock) -> bool:
        visual = NormalizedVisualPayload.from_metadata(block.metadata)
        return bool(visual and visual.visual_kind == "table" and visual.markdown_table)

    @staticmethod
    def _has_rows(table: TableBlock) -> bool:
        return bool(table.rows and table.columns)

    @staticmethod
    def _table_source(table: TableBlock) -> str:
        if table.source_sheet:
            return "spreadsheet"
        if table.cell_spans:
            return "deepdoc_tsr"
        if table.html:
            return "html"
        if table.markdown:
            return "markdown"
        return "unknown"

    @staticmethod
    def _confidence(table: TableBlock, visual: NormalizedVisualPayload | None) -> str:
        if table.rows and table.columns:
            return "high"
        if visual and visual.markdown_table:
            return visual.confidence
        if table.markdown or table.html:
            return "medium"
        return "low"


def parse_markdown_table(markdown: str) -> list[list[str]]:
    """Parse a simple Markdown pipe table into rows, preserving cell text."""

    rows: list[list[str]] = []
    for raw_line in (markdown or "").splitlines():
        line = raw_line.strip()
        if not line or "|" not in line:
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not any(cells):
            continue
        if _is_markdown_separator_row(cells):
            continue
        rows.append(cells)
    if len(rows) < 1:
        return []
    return rows


def parse_html_table(html: str) -> list[list[str]]:
    """Parse the first HTML table into rows."""

    soup = BeautifulSoup(html or "", "html.parser")
    table = soup.find("table") or soup
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [
            re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
            for cell in tr.find_all(["th", "td"])
        ]
        if any(cells):
            rows.append(cells)
    return rows


def _is_markdown_separator_row(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)
