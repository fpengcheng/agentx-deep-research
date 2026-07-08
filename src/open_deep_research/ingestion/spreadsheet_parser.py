"""production-grade spreadsheet parser for CSV/XLSX evidence ingestion."""

from __future__ import annotations

import base64
import re
from html import escape
from pathlib import Path

import pandas as pd

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    TableBlock,
    build_parse_quality_report,
    stable_block_id,
)
from open_deep_research.ingestion.html_parser import ParsedDocument

ILLEGAL_CHARACTERS_RE = re.compile(r"[\000-\010]|[\013-\014]|[\016-\037]")


class SpreadsheetParser:
    """Workbook-first parser for table and worksheet image evidence.

    Adapted from the vendored DeepDoc runtime. See vendor NOTICE for attribution.
    Modifications: emits AgentX DocumentBlock/TableBlock records with row ranges and media data URLs.
    """

    parser_version = "agentx-spreadsheet-v1"

    def __init__(self, *, chunk_rows: int = 256) -> None:
        self.chunk_rows = max(1, int(chunk_rows))

    def parse_file(self, path: str | Path, *, content_type: str | None = None) -> ParsedDocument:
        path = Path(path)
        workbook = self._load_workbook(path, content_type=content_type)
        formula_workbook = self._load_formula_workbook(path, content_type=content_type)
        resolved_content_type = self._content_type(path, content_type)

        blocks: list[DocumentBlock] = []
        cursor = 0
        warnings: list[str] = []
        formula_count = 0
        hyperlink_count = 0
        merged_range_count = 0
        for sheet_name in workbook.sheetnames:
            worksheet = workbook[sheet_name]
            formula_worksheet = formula_workbook[sheet_name] if formula_workbook and sheet_name in formula_workbook.sheetnames else None
            rows = self._rows_limited(worksheet)
            if not rows:
                continue
            table_blocks, cursor = self._table_blocks_for_sheet(
                sheet_name=sheet_name,
                rows=rows,
                worksheet=worksheet,
                formula_worksheet=formula_worksheet,
                start_index=len(blocks),
                cursor=cursor,
            )
            for block in table_blocks:
                formula_count += len(block.metadata.get("spreadsheet.formula_cells") or [])
                hyperlink_count += len(block.metadata.get("spreadsheet.hyperlinks") or [])
                merged_range_count += len(block.metadata.get("spreadsheet.merged_ranges") or [])
            blocks.extend(table_blocks)
            image_blocks, cursor = self._image_blocks_for_sheet(
                worksheet=worksheet,
                sheet_name=sheet_name,
                start_index=len(blocks),
                cursor=cursor,
            )
            blocks.extend(image_blocks)

        if not blocks:
            warnings.append("empty_workbook")

        parse_quality = build_parse_quality_report(
            parser=self.parser_version,
            blocks=blocks,
            warnings=warnings,
        )
        clean_text = "\n\n".join(block.text for block in blocks).strip()
        return ParsedDocument(
            title=path.stem,
            clean_text=clean_text,
            content_type=resolved_content_type,
            blocks=blocks,
            parse_quality=parse_quality,
            metadata={
                "low_content": len(clean_text) < 500,
                "structured_blocks": [block.to_dict() for block in blocks],
                "parse_quality": parse_quality.to_dict(),
                "spreadsheet_parse_trace": {
                    "parser": self.parser_version,
                    "sheet_count": len(workbook.sheetnames),
                    "chunk_rows": self.chunk_rows,
                    "formula_count": formula_count,
                    "hyperlink_count": hyperlink_count,
                    "merged_range_count": merged_range_count,
                },
            },
        )

    def _load_workbook(self, path: Path, *, content_type: str | None):
        from openpyxl import Workbook, load_workbook

        if path.suffix.lower() == ".csv" or "csv" in (content_type or "").lower():
            frame = pd.read_csv(path, on_bad_lines="skip")
            return self._dataframe_to_workbook({path.stem or "Data": frame})

        try:
            return load_workbook(path, data_only=True)
        except Exception:
            try:
                frames = pd.read_excel(path, sheet_name=None)
            except Exception:
                try:
                    frame = pd.read_excel(path, engine="calamine")
                    frames = {"Data": frame}
                except Exception as exc:
                    raise RuntimeError(f"Failed to parse spreadsheet: {exc}") from exc
            workbook = Workbook()
            workbook.remove(workbook.active)
            for sheet_name, frame in frames.items():
                cleaned = self._clean_dataframe(frame)
                worksheet = workbook.create_sheet(title=str(sheet_name)[:31] or "Data")
                for col_num, column_name in enumerate(cleaned.columns, 1):
                    worksheet.cell(row=1, column=col_num, value=str(column_name))
                for row_num, row in enumerate(cleaned.values, 2):
                    for col_num, value in enumerate(row, 1):
                        worksheet.cell(row=row_num, column=col_num, value=value)
            return workbook

    @staticmethod
    def _load_formula_workbook(path: Path, *, content_type: str | None):
        if path.suffix.lower() == ".csv" or "csv" in (content_type or "").lower():
            return None
        try:
            from openpyxl import load_workbook

            return load_workbook(path, data_only=False)
        except Exception:
            return None

    def _dataframe_to_workbook(self, frames: dict[str, pd.DataFrame]):
        from openpyxl import Workbook

        workbook = Workbook()
        workbook.remove(workbook.active)
        for sheet_name, frame in frames.items():
            cleaned = self._clean_dataframe(frame)
            worksheet = workbook.create_sheet(title=str(sheet_name)[:31] or "Data")
            for col_num, column_name in enumerate(cleaned.columns, 1):
                worksheet.cell(row=1, column=col_num, value=str(column_name))
            for row_num, row in enumerate(cleaned.values, 2):
                for col_num, value in enumerate(row, 1):
                    worksheet.cell(row=row_num, column=col_num, value=value)
        return workbook

    @staticmethod
    def _clean_dataframe(frame: pd.DataFrame) -> pd.DataFrame:
        def clean_cell(value):
            if isinstance(value, str):
                return ILLEGAL_CHARACTERS_RE.sub(" ", value)
            return value

        return frame.apply(lambda column: column.map(clean_cell)).fillna("")

    def _rows_limited(self, worksheet) -> list[list[str]]:
        actual_rows = self._actual_row_count(worksheet)
        if actual_rows <= 0:
            return []
        rows = []
        for row in worksheet.iter_rows(min_row=1, max_row=actual_rows):
            values = [self._cell_text(cell.value) for cell in row]
            while values and not values[-1]:
                values.pop()
            if any(values):
                rows.append(values)
        return rows

    @staticmethod
    def _actual_row_count(worksheet) -> int:
        max_row = worksheet.max_row or 0
        if max_row <= 10000:
            return max_row
        max_col = min(worksheet.max_column or 1, 50)

        def row_has_data(row_index: int) -> bool:
            for col_index in range(1, max_col + 1):
                value = worksheet.cell(row=row_index, column=col_index).value
                if value is not None and str(value).strip():
                    return True
            return False

        if not any(row_has_data(i) for i in range(1, min(101, max_row + 1))):
            return 0

        left, right = 1, max_row
        last_data_row = 1
        while left <= right:
            mid = (left + right) // 2
            found = False
            for row_index in range(mid, min(mid + 10, max_row + 1)):
                if row_has_data(row_index):
                    found = True
                    last_data_row = max(last_data_row, row_index)
                    break
            if found:
                left = mid + 1
            else:
                right = mid - 1
        for row_index in range(last_data_row, min(last_data_row + 500, max_row + 1)):
            if row_has_data(row_index):
                last_data_row = row_index
        return last_data_row

    def _table_blocks_for_sheet(
        self,
        *,
        sheet_name: str,
        rows: list[list[str]],
        worksheet,
        formula_worksheet,
        start_index: int,
        cursor: int,
    ) -> tuple[list[DocumentBlock], int]:
        if not rows:
            return [], cursor
        header = rows[0]
        data_rows = rows[1:] if len(rows) > 1 else []
        blocks: list[DocumentBlock] = []
        if not data_rows:
            data_rows = rows
        for chunk_index, offset in enumerate(range(0, len(data_rows), self.chunk_rows)):
            chunk_rows = data_rows[offset : offset + self.chunk_rows]
            row_start = 2 + offset if len(rows) > 1 else 1 + offset
            row_end = row_start + len(chunk_rows) - 1
            text = self._retrieval_text(header, chunk_rows, sheet_name=sheet_name)
            if not text:
                continue
            char_start = cursor
            char_end = char_start + len(text)
            metadata_row_start = 1 if header else row_start
            table = TableBlock(
                html=self._html_table(header, chunk_rows, caption=sheet_name),
                markdown=_markdown_table(header, chunk_rows),
                caption=sheet_name,
                header_rows=[header] if header else [],
                rows=chunk_rows,
                columns=header,
                source_sheet=sheet_name,
                row_start=row_start,
                row_end=row_end,
                col_start=1,
                col_end=max(len(header), max((len(row) for row in chunk_rows), default=0)),
                cell_spans=self._cell_spans_for_range(
                    worksheet,
                    row_start=metadata_row_start,
                    row_end=row_end,
                ),
            )
            formula_cells = self._formula_cells_for_range(
                formula_worksheet,
                row_start=row_start,
                row_end=row_end,
            )
            hyperlinks = self._hyperlinks_for_range(
                formula_worksheet or worksheet,
                row_start=row_start,
                row_end=row_end,
            )
            merged_ranges = self._merged_ranges_for_range(
                worksheet,
                row_start=metadata_row_start,
                row_end=row_end,
            )
            quality_flags = list(table.quality_flags)
            if table.cell_spans:
                quality_flags.append("merged_cells")
            if formula_cells:
                quality_flags.append("formula_cells")
            if hyperlinks:
                quality_flags.append("hyperlinks")
            table.quality_flags = quality_flags
            block_index = start_index + len(blocks)
            blocks.append(
                DocumentBlock(
                    block_id=stable_block_id(
                        prefix="SHEET",
                        index=block_index,
                        block_type=BlockType.TABLE,
                        text=text,
                    ),
                    block_type=BlockType.TABLE,
                    text=text,
                    section_path=[sheet_name],
                    char_start=char_start,
                    char_end=char_end,
                    layout_type=LayoutType.TABLE,
                    table=table,
                    parser_name=self.parser_version,
                    metadata={
                        "parser.source_sheet": sheet_name,
                        "parser.source_row_start": row_start,
                        "parser.source_row_end": row_end,
                        "parser.source_col_start": 1,
                        "parser.source_col_end": table.col_end,
                        "spreadsheet.chunk_index": chunk_index,
                        "spreadsheet.merged_ranges": merged_ranges,
                        "spreadsheet.formula_cells": formula_cells,
                        "spreadsheet.hyperlinks": hyperlinks,
                        "spreadsheet.has_formulas": bool(formula_cells),
                        "spreadsheet.has_hyperlinks": bool(hyperlinks),
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            )
            cursor = char_end + 2
        return blocks, cursor

    def _image_blocks_for_sheet(
        self,
        *,
        worksheet,
        sheet_name: str,
        start_index: int,
        cursor: int,
    ) -> tuple[list[DocumentBlock], int]:
        blocks: list[DocumentBlock] = []
        for image_index, image in enumerate(getattr(worksheet, "_images", []) or []):
            try:
                image_bytes = image._data()
            except Exception:
                continue
            anchor = getattr(image, "anchor", None)
            row_from = col_from = row_to = col_to = None
            if anchor is not None and hasattr(anchor, "_from"):
                row_from = int(anchor._from.row) + 1
                col_from = int(anchor._from.col) + 1
                if hasattr(anchor, "_to"):
                    row_to = int(anchor._to.row) + 1
                    col_to = int(anchor._to.col) + 1
                else:
                    row_to = row_from
                    col_to = col_from
            content_type = "image/png"
            encoded = base64.b64encode(image_bytes).decode("ascii")
            text = f"Worksheet image in {sheet_name}"
            if row_from and col_from:
                text = f"{text} at row {row_from}, column {col_from}"
            char_start = cursor
            char_end = char_start + len(text)
            block_index = start_index + len(blocks)
            blocks.append(
                DocumentBlock(
                    block_id=stable_block_id(
                        prefix="SHEETIMG",
                        index=block_index,
                        block_type=BlockType.IMAGE,
                        text=text,
                    ),
                    block_type=BlockType.IMAGE,
                    text=text,
                    section_path=[sheet_name],
                    char_start=char_start,
                    char_end=char_end,
                    layout_type=LayoutType.FIGURE,
                    image_ref=f"spreadsheet-image://{sheet_name}/{image_index}",
                    parser_name=self.parser_version,
                    metadata={
                        "parser.source_sheet": sheet_name,
                        "parser.source_row_start": row_from,
                        "parser.source_row_end": row_to,
                        "parser.source_col_start": col_from,
                        "parser.source_col_end": col_to,
                        "parser.image_extraction_route": "openpyxl_worksheet_image",
                        "media.data_url": f"data:{content_type};base64,{encoded}",
                        "media.mime_type": content_type,
                        "image_data_url": f"data:{content_type};base64,{encoded}",
                        "image_mime_type": content_type,
                        "spreadsheet.image_index": image_index,
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            )
            cursor = char_end + 2
        return blocks, cursor

    @staticmethod
    def _cell_spans_for_range(worksheet, *, row_start: int, row_end: int) -> list[dict]:
        spans = []
        for merged_range in getattr(worksheet.merged_cells, "ranges", []) or []:
            if merged_range.max_row < row_start or merged_range.min_row > row_end:
                continue
            spans.append(
                {
                    "range": str(merged_range),
                    "row_start": int(merged_range.min_row),
                    "row_end": int(merged_range.max_row),
                    "col_start": int(merged_range.min_col),
                    "col_end": int(merged_range.max_col),
                }
            )
        return spans

    @staticmethod
    def _merged_ranges_for_range(worksheet, *, row_start: int, row_end: int) -> list[str]:
        return [
            span["range"]
            for span in SpreadsheetParser._cell_spans_for_range(
                worksheet,
                row_start=row_start,
                row_end=row_end,
            )
        ]

    @staticmethod
    def _formula_cells_for_range(worksheet, *, row_start: int, row_end: int) -> list[dict]:
        if worksheet is None:
            return []
        cells = []
        max_col = worksheet.max_column or 0
        for row_index in range(row_start, row_end + 1):
            for col_index in range(1, max_col + 1):
                cell = worksheet.cell(row=row_index, column=col_index)
                value = cell.value
                if isinstance(value, str) and value.startswith("="):
                    cells.append(
                        {
                            "cell": cell.coordinate,
                            "row": row_index,
                            "col": col_index,
                            "formula": value,
                        }
                    )
        return cells

    @staticmethod
    def _hyperlinks_for_range(worksheet, *, row_start: int, row_end: int) -> list[dict]:
        if worksheet is None:
            return []
        links = []
        max_col = worksheet.max_column or 0
        for row_index in range(row_start, row_end + 1):
            for col_index in range(1, max_col + 1):
                cell = worksheet.cell(row=row_index, column=col_index)
                hyperlink = getattr(cell, "hyperlink", None)
                target = getattr(hyperlink, "target", None) if hyperlink else None
                if target:
                    links.append(
                        {
                            "cell": cell.coordinate,
                            "row": row_index,
                            "col": col_index,
                            "target": str(target),
                            "text": SpreadsheetParser._cell_text(cell.value),
                        }
                    )
        return links

    @staticmethod
    def _retrieval_text(header: list[str], rows: list[list[str]], *, sheet_name: str) -> str:
        lines = []
        for row in rows:
            fields = []
            for index, value in enumerate(row):
                if not value:
                    continue
                label = header[index] if index < len(header) else ""
                fields.append(f"{label}: {value}" if label else value)
            if fields:
                suffix = f" -- {sheet_name}" if "sheet" not in sheet_name.lower() else ""
                lines.append("; ".join(fields) + suffix)
        return "\n".join(lines).strip()

    @staticmethod
    def _html_table(header: list[str], rows: list[list[str]], *, caption: str) -> str:
        output = [f"<table><caption>{escape(caption)}</caption>"]
        if header:
            output.append("<tr>" + "".join(f"<th>{escape(cell)}</th>" for cell in header) + "</tr>")
        for row in rows:
            output.append("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>")
        output.append("</table>")
        return "".join(output)

    @staticmethod
    def _cell_text(value) -> str:
        if value is None:
            return ""
        return ILLEGAL_CHARACTERS_RE.sub(" ", str(value)).strip()

    @staticmethod
    def _content_type(path: Path, content_type: str | None) -> str:
        if content_type:
            return content_type
        if path.suffix.lower() == ".csv":
            return "text/csv"
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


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
