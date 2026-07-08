"""HTML parsing for full-text evidence ingestion."""

from __future__ import annotations

from dataclasses import dataclass, field

from bs4 import BeautifulSoup
from markdownify import markdownify

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    ParseQualityReport,
    TableBlock,
    build_parse_quality_report,
    stable_block_id,
)


@dataclass
class ParsedDocument:
    """Clean-ish text and extracted metadata from a source document."""

    title: str | None
    clean_text: str
    content_type: str | None
    blocks: list[DocumentBlock] = field(default_factory=list)
    parse_quality: ParseQualityReport | None = None
    metadata: dict = field(default_factory=dict)


class HTMLParser:
    """Extract readable text and structured blocks from HTML."""

    parser_version = "agentx-html-v1"

    def __init__(self, *, table_row_budget: int = 128) -> None:
        self.table_row_budget = max(1, int(table_row_budget))

    def parse(self, html: str, *, content_type: str | None = "text/html") -> ParsedDocument:
        soup = BeautifulSoup(html or "", "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        for comment in soup.find_all(string=lambda text: getattr(text, "__class__", None).__name__ == "Comment"):
            comment.extract()
        for tag in soup.find_all(True):
            tag.attrs.pop("style", None)

        title = self._extract_title(soup)
        headings = [
            " ".join(tag.get_text(" ", strip=True).split())
            for tag in soup.find_all(["h1", "h2", "h3"])
            if tag.get_text(" ", strip=True)
        ]
        body = soup.body or soup
        blocks = self._extract_blocks(body)
        if blocks:
            clean_text = self._normalize(
                "\n\n".join(
                    block.text
                    for block in blocks
                    if block.block_type != BlockType.HEADER_FOOTER
                    and not block.metadata.get("boilerplate_candidate")
                )
            )
        else:
            markdown_text = markdownify(str(body), heading_style="ATX")
            clean_text = self._normalize(markdown_text)
        parse_quality = build_parse_quality_report(
            parser=self.parser_version,
            blocks=blocks,
            warnings=[] if clean_text else ["empty_clean_text"],
        )
        metadata = {
            "headings": headings[:50],
            "low_content": len(clean_text) < 500,
            "structured_blocks": [block.to_dict() for block in blocks],
            "parse_quality": parse_quality.to_dict(),
            "html_parse_trace": {
                "parser": self.parser_version,
                "block_count": len(blocks),
                "table_count": len([block for block in blocks if block.block_type == BlockType.TABLE]),
                "image_count": len([block for block in blocks if block.block_type == BlockType.IMAGE]),
                "link_count": len(soup.find_all("a", href=True)),
            },
        }
        return ParsedDocument(
            title=title,
            clean_text=clean_text,
            content_type=content_type,
            blocks=blocks,
            parse_quality=parse_quality,
            metadata=metadata,
        )

    def _extract_blocks(self, body) -> list[DocumentBlock]:
        block_tags = {
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "p",
            "header",
            "footer",
            "nav",
            "aside",
            "li",
            "blockquote",
            "pre",
            "code",
            "table",
            "figure",
            "img",
            "caption",
            "figcaption",
        }
        blocks: list[DocumentBlock] = []
        section_stack: list[str] = []
        cursor = 0
        for tag in body.find_all(block_tags):
            if any(parent.name in block_tags for parent in tag.parents if parent is not body):
                continue
            block_type = self._block_type(tag.name)
            text = self._block_text(tag, block_type)
            if not text:
                continue
            if block_type == BlockType.IMAGE:
                block = self._image_block(tag, text, list(section_stack), cursor)
                if block is None:
                    continue
                blocks.append(block)
                cursor = (block.char_end or cursor) + 2
                continue
            if block_type == BlockType.HEADING:
                level = self._heading_level(tag.name)
                section_stack = section_stack[: max(0, level - 1)]
                section_stack.append(text.lstrip("# ").strip())
            section_path = list(section_stack)
            char_start = cursor
            char_end = char_start + len(text)
            cursor = char_end + 2
            blocks.append(
                DocumentBlock(
                    block_id=stable_block_id(
                        prefix="HTML",
                        index=len(blocks),
                        block_type=block_type,
                        text=text,
                    ),
                    block_type=block_type,
                    text=text,
                    section_path=section_path,
                    char_start=char_start,
                    char_end=char_end,
                    table=None,
                    metadata={
                        "tag": tag.name,
                        "dom_path": self._dom_path(tag),
                        "parser.dom_path": self._dom_path(tag),
                        "heading_level": self._heading_level(tag.name)
                        if block_type == BlockType.HEADING
                        else None,
                        "quoted": tag.name == "blockquote",
                        "boilerplate_candidate": self._is_boilerplate_candidate(tag),
                        "html.links": self._links(tag),
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            )
            if block_type == BlockType.TABLE:
                blocks.pop()
                table_blocks = self._table_blocks(tag, section_path, cursor - (char_end - char_start + 2))
                blocks.extend(table_blocks)
                if table_blocks:
                    cursor = max((block.char_end or cursor) for block in table_blocks) + 2
        return blocks

    def _block_text(self, tag, block_type: BlockType) -> str:
        if block_type == BlockType.TABLE:
            return self._normalize(markdownify(str(tag), heading_style="ATX"))
        if block_type == BlockType.CODE:
            return tag.get_text("\n", strip=True)
        if block_type == BlockType.IMAGE:
            img = tag if tag.name == "img" else tag.find("img")
            caption = tag.find("figcaption") if tag.name == "figure" else None
            parts = []
            if img is not None:
                for key in ("alt", "title"):
                    value = " ".join(str(img.get(key) or "").split())
                    if value and value not in parts:
                        parts.append(value)
            caption_text = " ".join(caption.get_text(" ", strip=True).split()) if caption else ""
            if caption_text and caption_text not in parts:
                parts.append(caption_text)
            return " | ".join(parts) if parts else "HTML image"
        text = " ".join(tag.get_text(" ", strip=True).split())
        if block_type == BlockType.LIST_ITEM:
            return f"- {text}" if text else ""
        if block_type == BlockType.HEADING:
            level = self._heading_level(tag.name)
            return f"{'#' * min(level, 6)} {text}" if text else ""
        return text

    def _extract_table_payload(self, tag) -> TableBlock:
        markdown = self._normalize(markdownify(str(tag), heading_style="ATX"))
        caption_tag = tag.find("caption")
        caption = " ".join(caption_tag.get_text(" ", strip=True).split()) if caption_tag else None
        header_rows: list[list[str]] = []
        body_rows: list[list[str]] = []

        thead = tag.find("thead")
        if thead:
            for row in thead.find_all("tr"):
                cells = self._table_cells(row, {"th", "td"})
                if cells:
                    header_rows.append(cells)

        tbody_rows = []
        for tbody in tag.find_all("tbody"):
            tbody_rows.extend(tbody.find_all("tr"))
        body_sources = tbody_rows or tag.find_all("tr")
        for row_index, row in enumerate(body_sources):
            cells = self._table_cells(row, {"th", "td"})
            if not cells:
                continue
            if not header_rows and row_index == 0 and row.find_all("th"):
                header_rows.append(cells)
                continue
            body_rows.append(cells)

        columns = header_rows[0] if header_rows else []
        has_colspan = any(cell.has_attr("colspan") for cell in tag.find_all(["th", "td"]))
        has_rowspan = any(cell.has_attr("rowspan") for cell in tag.find_all(["th", "td"]))
        return TableBlock(
            html=str(tag),
            markdown=markdown,
            caption=caption,
            header_rows=header_rows,
            rows=body_rows,
            columns=columns,
            has_colspan=has_colspan,
            has_rowspan=has_rowspan,
        )

    def _table_blocks(self, tag, section_path: list[str], cursor: int) -> list[DocumentBlock]:
        rows = tag.find_all("tr")
        if not rows:
            text = self._block_text(tag, BlockType.TABLE)
            if not text:
                return []
            return [
                DocumentBlock(
                    block_id=stable_block_id(prefix="HTML", index=0, block_type=BlockType.TABLE, text=text),
                    block_type=BlockType.TABLE,
                    text=text,
                    section_path=list(section_path),
                    char_start=cursor,
                    char_end=cursor + len(text),
                    table=self._extract_table_payload(tag),
                    metadata={
                        "tag": tag.name,
                        "dom_path": self._dom_path(tag),
                        "parser.dom_path": self._dom_path(tag),
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            ]

        chunks = []
        header_rows = [row for row in rows if row.find_all("th")]
        body_rows = [row for row in rows if row not in header_rows]
        body_source = body_rows or rows
        for chunk_index, start in enumerate(range(0, len(body_source), self.table_row_budget)):
            chunk_rows = body_source[start : start + self.table_row_budget]
            soup = BeautifulSoup("<table></table>", "html.parser")
            new_table = soup.table
            caption = tag.find("caption")
            if caption:
                new_table.append(BeautifulSoup(str(caption), "html.parser"))
            for header in header_rows[:2]:
                new_table.append(BeautifulSoup(str(header), "html.parser"))
            for row in chunk_rows:
                new_table.append(BeautifulSoup(str(row), "html.parser"))
            text = self._normalize(markdownify(str(new_table), heading_style="ATX"))
            if not text:
                continue
            char_start = cursor
            char_end = char_start + len(text)
            table = self._extract_table_payload(new_table)
            table.row_start = start + 1
            table.row_end = start + len(chunk_rows)
            chunks.append(
                DocumentBlock(
                    block_id=stable_block_id(
                        prefix="HTMLTBL",
                        index=chunk_index,
                        block_type=BlockType.TABLE,
                        text=text,
                    ),
                    block_type=BlockType.TABLE,
                    text=text,
                    section_path=list(section_path),
                    char_start=char_start,
                    char_end=char_end,
                    table=table,
                    metadata={
                        "tag": "table",
                        "dom_path": self._dom_path(tag),
                        "parser.dom_path": self._dom_path(tag),
                        "html.table_chunk_index": chunk_index,
                        "parser.source_row_start": table.row_start,
                        "parser.source_row_end": table.row_end,
                        "should_index": True,
                        "should_cite": True,
                    },
                )
            )
            cursor = char_end + 2
        return chunks

    @staticmethod
    def _table_cells(row, allowed_tags: set[str]) -> list[str]:
        cells = []
        for cell in row.find_all(list(allowed_tags), recursive=False):
            text = " ".join(cell.get_text(" ", strip=True).split())
            if text:
                cells.append(text)
        return cells

    @staticmethod
    def _block_type(tag_name: str) -> BlockType:
        if tag_name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            return BlockType.HEADING
        if tag_name in {"header", "footer", "nav", "aside"}:
            return BlockType.HEADER_FOOTER
        if tag_name == "li":
            return BlockType.LIST_ITEM
        if tag_name == "table":
            return BlockType.TABLE
        if tag_name in {"figure", "img"}:
            return BlockType.IMAGE
        if tag_name in {"pre", "code"}:
            return BlockType.CODE
        if tag_name in {"caption", "figcaption"}:
            return BlockType.CAPTION
        return BlockType.PARAGRAPH

    @staticmethod
    def _heading_level(tag_name: str) -> int:
        if len(tag_name) == 2 and tag_name.startswith("h") and tag_name[1].isdigit():
            return int(tag_name[1])
        return 0

    @staticmethod
    def _extract_title(soup: BeautifulSoup) -> str | None:
        title_tag = soup.find("title")
        if title_tag and title_tag.get_text(strip=True):
            return " ".join(title_tag.get_text(" ", strip=True).split())
        h1 = soup.find("h1")
        if h1 and h1.get_text(strip=True):
            return " ".join(h1.get_text(" ", strip=True).split())
        return None

    @staticmethod
    def _dom_path(tag) -> str:
        parts = []
        cursor = tag
        while cursor is not None and getattr(cursor, "name", None):
            parts.append(str(cursor.name))
            cursor = cursor.parent
        return " > ".join(reversed(parts))

    def _image_block(
        self,
        tag,
        text: str,
        section_path: list[str],
        cursor: int,
    ) -> DocumentBlock | None:
        img = tag if tag.name == "img" else tag.find("img")
        if img is None:
            return None
        src = str(img.get("src") or "").strip()
        if not src and not text:
            return None
        metadata = {
            "tag": tag.name,
            "dom_path": self._dom_path(tag),
            "parser.dom_path": self._dom_path(tag),
            "parser.image_extraction_route": "html_img_tag",
            "html.image_src": src,
            "html.image_alt": " ".join(str(img.get("alt") or "").split()),
            "html.image_title": " ".join(str(img.get("title") or "").split()),
            "html.links": self._links(tag),
            "should_index": True,
            "should_cite": True,
        }
        for attr, meta_key in (("width", "media.width"), ("height", "media.height")):
            value = str(img.get(attr) or "").strip()
            if value:
                metadata[meta_key] = value
        if src.startswith("data:image/"):
            metadata["media.data_url"] = src
            metadata["image_data_url"] = src
            metadata["media.mime_type"] = src.split(";", 1)[0].replace("data:", "")
        elif src:
            metadata["media.url"] = src
        return DocumentBlock(
            block_id=stable_block_id(
                prefix="HTMLIMG",
                index=cursor,
                block_type=BlockType.IMAGE,
                text=text,
            ),
            block_type=BlockType.IMAGE,
            text=text,
            section_path=list(section_path),
            char_start=cursor,
            char_end=cursor + len(text),
            layout_type=LayoutType.FIGURE,
            image_ref=src or f"html-image://{cursor}",
            parser_name=self.parser_version,
            metadata=metadata,
        )

    @staticmethod
    def _links(tag) -> list[dict[str, str]]:
        links = []
        for anchor in tag.find_all("a", href=True):
            href = str(anchor.get("href") or "").strip()
            label = " ".join(anchor.get_text(" ", strip=True).split())
            if href:
                links.append({"href": href, "text": label})
        return links[:20]

    @staticmethod
    def _is_boilerplate_candidate(tag) -> bool:
        names = {str(getattr(parent, "name", "")).lower() for parent in [tag, *list(tag.parents)]}
        if names & {"nav", "footer", "header", "aside"}:
            return True
        role = str(tag.get("role") or "").lower() if hasattr(tag, "get") else ""
        return role in {"banner", "contentinfo", "navigation", "complementary"}

    @staticmethod
    def _normalize(text: str) -> str:
        lines = [" ".join(line.strip().split()) for line in text.splitlines()]
        output: list[str] = []
        blank = False
        for line in lines:
            if not line:
                if not blank:
                    output.append("")
                blank = True
                continue
            output.append(line)
            blank = False
        return "\n".join(output).strip()
