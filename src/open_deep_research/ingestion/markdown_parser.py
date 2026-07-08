"""Structured Markdown parser with table and fenced-code preservation."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup
from markdownify import markdownify

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    TableBlock,
    build_parse_quality_report,
    stable_block_id,
)
from open_deep_research.ingestion.html_parser import ParsedDocument


class MarkdownParser:
    parser_version = "agentx-markdown-v1"

    def parse(self, payload: str, *, content_type: str | None = "text/markdown") -> ParsedDocument:
        blocks: list[DocumentBlock] = []
        section_path: list[str] = []
        cursor = 0
        index = 0
        lines = (payload or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                cursor += len(line) + 1
                continue

            if self._is_fence_start(line):
                start = cursor
                code_lines = [line]
                fence = self._fence_marker(line)
                i += 1
                cursor += len(line) + 1
                while i < len(lines):
                    code_lines.append(lines[i])
                    cursor += len(lines[i]) + 1
                    if self._is_fence_close(lines[i], fence):
                        i += 1
                        break
                    i += 1
                text = "\n".join(code_lines).strip()
                blocks.append(
                    self._block(
                        index,
                        BlockType.CODE,
                        text,
                        section_path,
                        start,
                        cursor,
                        metadata={"markdown.protected_range": "fenced_code"},
                    )
                )
                index += 1
                continue

            if self._is_math_block_start(line):
                start = cursor
                math_lines = [line]
                delimiter = self._math_delimiter(line)
                i += 1
                cursor += len(line) + 1
                if not self._is_math_block_close(line, delimiter, opening_line=True):
                    while i < len(lines):
                        math_lines.append(lines[i])
                        cursor += len(lines[i]) + 1
                        if self._is_math_block_close(lines[i], delimiter):
                            i += 1
                            break
                        i += 1
                text = "\n".join(math_lines).strip()
                blocks.append(
                    self._block(
                        index,
                        BlockType.EQUATION,
                        text,
                        section_path,
                        start,
                        cursor,
                        layout_type=LayoutType.EQUATION,
                        metadata={
                            "markdown.protected_range": "math_block",
                            "markdown.math_delimiter": delimiter,
                        },
                    )
                )
                index += 1
                continue

            if self._is_html_table_start(lines, i):
                start = cursor
                table_lines: list[str] = []
                while i < len(lines):
                    table_lines.append(lines[i])
                    cursor += len(lines[i]) + 1
                    if "</table>" in lines[i].lower():
                        i += 1
                        break
                    i += 1
                text = "\n".join(table_lines).strip()
                blocks.append(
                    self._block(
                        index,
                        BlockType.TABLE,
                        text,
                        section_path,
                        start,
                        cursor,
                        table=self._html_table_payload(text),
                        metadata={"markdown.protected_range": "html_table"},
                    )
                )
                index += 1
                continue

            if self._is_table_start(lines, i):
                start = cursor
                table_lines: list[str] = []
                while i < len(lines) and "|" in lines[i] and lines[i].strip():
                    table_lines.append(lines[i])
                    cursor += len(lines[i]) + 1
                    i += 1
                protected_range = (
                    "markdown_table"
                    if any(self._is_table_separator(line) for line in table_lines)
                    else "markdown_table_borderless"
                )
                text = "\n".join(table_lines).strip()
                blocks.append(
                    self._block(
                        index,
                        BlockType.TABLE,
                        text,
                        section_path,
                        start,
                        cursor,
                        table=self._table_payload(table_lines),
                        metadata={"markdown.protected_range": protected_range},
                    )
                )
                index += 1
                continue

            paragraph_lines = [line]
            start = cursor
            cursor += len(line) + 1
            i += 1
            while (
                i < len(lines)
                and lines[i].strip()
                and not self._is_table_start(lines, i)
                and not self._is_html_table_start(lines, i)
            ):
                if self._is_fence_start(lines[i]):
                    break
                paragraph_lines.append(lines[i])
                cursor += len(lines[i]) + 1
                i += 1
            text = "\n".join(paragraph_lines).strip()
            heading = re.match(r"^(#{1,6})\s+(.+)$", text)
            if heading:
                level = len(heading.group(1))
                title = heading.group(2).strip()
                section_path = section_path[: max(0, level - 1)]
                section_path.append(title)
                block_type = BlockType.HEADING
                layout_type = LayoutType.TITLE
            else:
                stripped = text.lstrip()
                if stripped.startswith(("- ", "* ", "+ ")) or re.match(r"^\d+\.\s+", stripped):
                    block_type = BlockType.LIST_ITEM
                elif stripped.startswith(">"):
                    block_type = BlockType.PARAGRAPH
                else:
                    block_type = BlockType.PARAGRAPH
                layout_type = LayoutType.TEXT
            blocks.append(
                self._block(
                    index,
                    block_type,
                    text,
                    section_path,
                    start,
                    cursor,
                    layout_type=layout_type,
                )
            )
            index += 1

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
                "markdown_parse_trace": {
                    "parser": self.parser_version,
                    "block_count": len(blocks),
                    "table_count": len([block for block in blocks if block.block_type == BlockType.TABLE]),
                    "code_count": len([block for block in blocks if block.block_type == BlockType.CODE]),
                    "equation_count": len([block for block in blocks if block.block_type == BlockType.EQUATION]),
                },
            },
        )

    @staticmethod
    def _is_table_start(lines: list[str], index: int) -> bool:
        if index + 1 >= len(lines) or "|" not in lines[index]:
            return False
        if MarkdownParser._is_table_separator(lines[index + 1]):
            return True
        return MarkdownParser._looks_like_borderless_table_row(
            lines[index]
        ) and MarkdownParser._looks_like_borderless_table_row(lines[index + 1])

    @staticmethod
    def _is_table_separator(line: str) -> bool:
        return re.search(r"\|?\s*:?-{3,}:?\s*(?:\||$)", line) is not None

    @staticmethod
    def _looks_like_borderless_table_row(line: str) -> bool:
        stripped = line.strip().strip("|")
        if not stripped or "|" not in stripped:
            return False
        cells = [cell.strip() for cell in stripped.split("|")]
        return len([cell for cell in cells if cell]) >= 2

    @staticmethod
    def _is_html_table_start(lines: list[str], index: int) -> bool:
        return "<table" in lines[index].lower()

    @staticmethod
    def _is_math_block_start(line: str) -> bool:
        stripped = line.strip()
        return (
            stripped.startswith("$$")
            or stripped.startswith("\\[")
            or stripped.startswith("\\begin{equation")
            or stripped.startswith("\\begin{align")
        )

    @staticmethod
    def _math_delimiter(line: str) -> str:
        stripped = line.strip()
        if stripped.startswith("$$"):
            return "$$"
        if stripped.startswith("\\["):
            return "\\]"
        if stripped.startswith("\\begin{align"):
            return "\\end{align}"
        return "\\end{equation}"

    @staticmethod
    def _is_math_block_close(line: str, delimiter: str, *, opening_line: bool = False) -> bool:
        stripped = line.strip()
        if delimiter == "$$":
            if opening_line:
                return stripped.endswith("$$") and len(stripped) > 2
            return stripped.endswith("$$")
        return delimiter in stripped

    @staticmethod
    def _is_fence_start(line: str) -> bool:
        return re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", line.strip()) is not None

    @staticmethod
    def _fence_marker(line: str) -> tuple[str, int]:
        match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", line.strip())
        marker = match.group(1) if match else "```"
        return marker[0], len(marker)

    @staticmethod
    def _is_fence_close(line: str, fence: tuple[str, int]) -> bool:
        char, length = fence
        return re.match(rf"^[ \t]{{0,3}}{re.escape(char)}{{{length},}}\s*$", line.strip()) is not None

    @staticmethod
    def _table_payload(lines: list[str]) -> TableBlock:
        rows = [
            [cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in lines
            if "|" in line and not MarkdownParser._is_table_separator(line)
        ]
        header = rows[0] if rows else []
        body = rows[1:] if len(rows) > 1 else []
        return TableBlock(
            markdown="\n".join(lines),
            header_rows=[header] if header else [],
            rows=body,
            columns=header,
        )

    @staticmethod
    def _html_table_payload(html: str) -> TableBlock:
        soup = BeautifulSoup(html or "", "html.parser")
        table_tag = soup.find("table") or soup
        markdown = markdownify(str(table_tag), heading_style="ATX").strip()
        caption_tag = table_tag.find("caption") if hasattr(table_tag, "find") else None
        caption = " ".join(caption_tag.get_text(" ", strip=True).split()) if caption_tag else None
        header_rows: list[list[str]] = []
        body_rows: list[list[str]] = []
        for row_index, row in enumerate(table_tag.find_all("tr")):
            cells = [
                " ".join(cell.get_text(" ", strip=True).split())
                for cell in row.find_all(["th", "td"], recursive=False)
            ]
            cells = [cell for cell in cells if cell]
            if not cells:
                continue
            if row.find_all("th") or row_index == 0:
                if not body_rows:
                    header_rows.append(cells)
                    continue
            body_rows.append(cells)
        columns = header_rows[0] if header_rows else []
        has_colspan = bool(table_tag.find(attrs={"colspan": True})) if hasattr(table_tag, "find") else False
        has_rowspan = bool(table_tag.find(attrs={"rowspan": True})) if hasattr(table_tag, "find") else False
        return TableBlock(
            html=str(table_tag),
            markdown=markdown,
            caption=caption,
            header_rows=header_rows,
            rows=body_rows,
            columns=columns,
            has_colspan=has_colspan,
            has_rowspan=has_rowspan,
        )

    @staticmethod
    def _block(
        index: int,
        block_type: BlockType,
        text: str,
        section_path: list[str],
        char_start: int,
        char_end: int,
        *,
        layout_type: LayoutType = LayoutType.TEXT,
        table: TableBlock | None = None,
        metadata: dict | None = None,
    ) -> DocumentBlock:
        block_metadata = {"should_index": True, "should_cite": True}
        if metadata:
            block_metadata.update(metadata)
        return DocumentBlock(
            block_id=stable_block_id(prefix="MD", index=index, block_type=block_type, text=text),
            block_type=block_type,
            text=text,
            section_path=list(section_path),
            char_start=char_start,
            char_end=char_end,
            layout_type=layout_type,
            table=table,
            parser_name=MarkdownParser.parser_version,
            metadata=block_metadata,
        )
