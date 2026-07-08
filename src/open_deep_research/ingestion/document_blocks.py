"""Structured document blocks used between parsing, cleaning, and chunking."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class BlockType(StrEnum):
    """Normalized parser block types."""

    TEXT = "text"
    IMAGE = "image"
    EQUATION = "equation"
    TITLE = "title"
    ABSTRACT = "abstract"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"
    CODE = "code"
    CAPTION = "caption"
    FIGURE_CAPTION = "figure_caption"
    REFERENCE = "reference"
    HEADER_FOOTER = "header_footer"
    FOOTNOTE = "footnote"
    UNKNOWN = "unknown"


class LayoutType(StrEnum):
    """Optional layout labels aligned with richer parser outputs."""

    TEXT = "text"
    TITLE = "title"
    FIGURE = "figure"
    FIGURE_CAPTION = "figure_caption"
    TABLE = "table"
    TABLE_CAPTION = "table_caption"
    HEADER = "header"
    FOOTER = "footer"
    REFERENCE = "reference"
    EQUATION = "equation"
    BACKGROUND = "background"
    UNKNOWN = "unknown"


@dataclass
class BBox:
    """Bounding box in page coordinates."""

    x0: float
    x1: float
    top: float
    bottom: float
    page_num: int

    def to_list(self) -> list[float]:
        return [self.x0, self.x1, self.top, self.bottom]

    @classmethod
    def from_list(cls, raw: list[float], page_num: int = 0) -> BBox:
        return cls(
            x0=float(raw[0]),
            x1=float(raw[1]),
            top=float(raw[2]),
            bottom=float(raw[3]),
            page_num=int(page_num),
        )


@dataclass
class Position:
    """Position tuple aligned with parser-style `[page, x0, x1, top, bottom]`."""

    page_num: int
    x0: float
    x1: float
    top: float
    bottom: float

    def to_list(self) -> list[float]:
        return [self.page_num, self.x0, self.x1, self.top, self.bottom]

    @classmethod
    def from_list(cls, raw: list[Any]) -> Position:
        return cls(
            page_num=int(raw[0]),
            x0=float(raw[1]),
            x1=float(raw[2]),
            top=float(raw[3]),
            bottom=float(raw[4]),
        )


@dataclass
class TableBlock:
    """Optional structured table payload."""

    html: str | None = None
    markdown: str | None = None
    caption: str | None = None
    header_rows: list[list[str]] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    has_colspan: bool = False
    has_rowspan: bool = False
    source_sheet: str | None = None
    source_page: int | None = None
    row_start: int | None = None
    row_end: int | None = None
    col_start: int | None = None
    col_end: int | None = None
    cell_spans: list[dict[str, Any]] = field(default_factory=list)
    quality_flags: list[str] = field(default_factory=list)


@dataclass
class DocumentBlock:
    """A structural block extracted from a source document."""

    block_id: str
    block_type: BlockType
    text: str
    document_id: str = ""
    section_path: list[str] = field(default_factory=list)
    page_num: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    source_url: str | None = None
    bbox: BBox | None = None
    positions: list[Position] | None = None
    layout_type: LayoutType = LayoutType.UNKNOWN
    section_id: str | None = None
    table: TableBlock | None = None
    image_ref: str | None = None
    image_description: str | None = None
    parser_name: str = "unknown"
    parser_confidence: float | None = None
    is_garbled: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["block_type"] = self.block_type.value
        payload["layout_type"] = self.layout_type.value
        return payload

    def to_chunk_metadata(self) -> dict[str, Any]:
        """Emit chunk-facing metadata while preserving existing metadata keys."""

        meta = dict(self.metadata)
        if self.page_num is not None:
            meta["page_num"] = self.page_num
        if self.bbox is not None:
            meta["bbox"] = self.bbox.to_list()
        if self.positions:
            meta["positions"] = [position.to_list() for position in self.positions]
        if self.section_path:
            meta["section_path"] = list(self.section_path)
        if self.section_id:
            meta["section_id"] = self.section_id
        if self.layout_type != LayoutType.UNKNOWN:
            meta["layout_type"] = self.layout_type.value
        if self.parser_name:
            meta["parser_name"] = self.parser_name
        if self.parser_confidence is not None:
            meta["parser_confidence"] = self.parser_confidence
        if self.is_garbled:
            meta["is_garbled"] = True
        if self.table is not None:
            meta["has_table"] = True
            meta["table_has_colspan"] = self.table.has_colspan
            meta["table_has_rowspan"] = self.table.has_rowspan
            meta["table.row_count"] = len(self.table.rows)
            meta["table.column_count"] = len(self.table.columns)
            meta["table.header_row_count"] = len(self.table.header_rows)
            if self.table.caption:
                meta["table.caption"] = self.table.caption
            if self.table.html:
                meta["table.html"] = self.table.html
            if self.table.markdown:
                meta["table.markdown"] = self.table.markdown
            if self.table.source_sheet:
                meta["table.source_sheet"] = self.table.source_sheet
            if self.table.source_page is not None:
                meta["table.source_page"] = self.table.source_page
            row_range = self._range_pair(self.table.row_start, self.table.row_end)
            col_range = self._range_pair(self.table.col_start, self.table.col_end)
            if row_range:
                meta["table.row_range"] = row_range
                meta["row_range"] = row_range
            if col_range:
                meta["table.col_range"] = col_range
                meta["col_range"] = col_range
            if self.table.cell_spans:
                meta["table.cell_spans"] = list(self.table.cell_spans)
            if self.table.quality_flags:
                meta["table.quality_flags"] = list(self.table.quality_flags)
        if self.image_ref:
            meta["image_ref"] = self.image_ref
            meta.setdefault("media.ref", self.image_ref)
        if self.image_description:
            meta["image_description"] = self.image_description
            meta.setdefault("media.description", self.image_description)
        for alias, canonical in (
            ("image_path", "media.artifact_path"),
            ("image_mime_type", "media.mime_type"),
            ("image_width", "media.width"),
            ("image_height", "media.height"),
        ):
            if alias in meta and canonical not in meta:
                meta[canonical] = meta[alias]
        return meta

    @staticmethod
    def _range_pair(start: int | None, end: int | None) -> list[int] | None:
        if start is None and end is None:
            return None
        if start is None:
            start = end
        if end is None:
            end = start
        if start is None or end is None:
            return None
        return [int(start), int(end)]

    @property
    def has_position(self) -> bool:
        return self.page_num is not None or self.bbox is not None or bool(self.positions)

    @property
    def is_media(self) -> bool:
        return self.block_type in {BlockType.IMAGE, BlockType.TABLE}

    @classmethod
    def from_parser_item(
        cls,
        item: dict[str, Any],
        document_id: str,
        parser_name: str,
    ) -> DocumentBlock:
        """Build a block from a parser-style normalized parser item."""

        raw_doc_type = str(item.get("doc_type_kwd") or "text").strip().lower()
        block_type_map = {
            "table": BlockType.TABLE,
            "image": BlockType.IMAGE,
            "figure": BlockType.IMAGE,
            "equation": BlockType.EQUATION,
            "title": BlockType.TITLE,
            "heading": BlockType.HEADING,
            "figure_caption": BlockType.FIGURE_CAPTION,
            "table_caption": BlockType.CAPTION,
            "reference": BlockType.REFERENCE,
            "text": BlockType.TEXT,
        }
        block_type = block_type_map.get(raw_doc_type, BlockType.TEXT)

        page_num = item.get("page_number")
        bbox = None
        if all(key in item for key in ("x0", "x1", "top", "bottom")):
            bbox = BBox(
                x0=float(item["x0"]),
                x1=float(item["x1"]),
                top=float(item["top"]),
                bottom=float(item["bottom"]),
                page_num=int(page_num or 0),
            )

        positions = None
        if item.get("positions"):
            positions = [Position.from_list(position) for position in item["positions"]]

        raw_layout = str(item.get("layout_type") or "").strip().lower().replace(" ", "_")
        try:
            layout_type = LayoutType(raw_layout) if raw_layout else LayoutType.UNKNOWN
        except ValueError:
            layout_type = LayoutType.UNKNOWN

        table = None
        if block_type == BlockType.TABLE:
            table = TableBlock(
                html=item.get("html") or item.get("table_html"),
                markdown=item.get("markdown") or item.get("table_markdown"),
                caption=item.get("caption") or item.get("table_caption"),
                header_rows=list(item.get("header_rows") or []),
                rows=list(item.get("rows") or []),
                columns=list(item.get("columns") or []),
                has_colspan=bool(item.get("has_colspan", False)),
                has_rowspan=bool(item.get("has_rowspan", False)),
                source_sheet=item.get("source_sheet"),
                source_page=int(item["source_page"]) if item.get("source_page") is not None else None,
                row_start=int(item["row_start"]) if item.get("row_start") is not None else None,
                row_end=int(item["row_end"]) if item.get("row_end") is not None else None,
                col_start=int(item["col_start"]) if item.get("col_start") is not None else None,
                col_end=int(item["col_end"]) if item.get("col_end") is not None else None,
                cell_spans=list(item.get("cell_spans") or []),
                quality_flags=list(item.get("quality_flags") or []),
            )

        metadata = dict(item.get("metadata") or {})
        for key in (
            "_pdf_positions",
            "context_above",
            "context_below",
            "position_int",
            "page_num_int",
            "top_int",
            "layoutno",
            "col_id",
            "position_tag",
            "layout_confidence",
            "ocr_confidence",
            "ocr_route",
            "table_structure_confidence",
            "image_path",
            "image_data_url",
            "image_mime_type",
            "source_sheet",
            "row_start",
            "row_end",
            "col_start",
            "col_end",
        ):
            if key in item and key not in metadata:
                metadata[key] = item[key]
        if raw_layout and "parser.layout_label" not in metadata:
            metadata["parser.layout_label"] = raw_layout
        if item.get("layout_confidence") is not None:
            metadata.setdefault("parser.layout_confidence", item.get("layout_confidence"))
        if item.get("ocr_confidence") is not None:
            metadata.setdefault("parser.ocr_confidence", item.get("ocr_confidence"))
        if item.get("ocr_route") is not None:
            metadata.setdefault("parser.ocr_route", item.get("ocr_route"))
        if item.get("table_structure_confidence") is not None:
            metadata.setdefault(
                "parser.table_structure_confidence",
                item.get("table_structure_confidence"),
            )

        return cls(
            block_id=item.get("block_id")
            or stable_block_id(
                prefix=document_id or "DOC",
                index=int(item.get("index") or 0),
                block_type=block_type,
                text=str(item.get("text") or ""),
            ),
            block_type=block_type,
            text=str(item.get("text") or ""),
            document_id=document_id,
            source_url=item.get("source_url"),
            page_num=int(page_num) if page_num is not None else None,
            bbox=bbox,
            positions=positions,
            layout_type=layout_type,
            section_path=list(item.get("section_path") or []),
            section_id=item.get("section_id"),
            table=table,
            image_ref=item.get("img_id") or item.get("image_ref") or item.get("media_ref"),
            image_description=item.get("image_description"),
            parser_name=parser_name,
            parser_confidence=item.get("parser_confidence"),
            is_garbled=bool(item.get("is_garbled", False)),
            metadata=metadata,
        )


@dataclass
class ParseQualityReport:
    """Parser quality counters suitable for trace and metric export."""

    parser: str
    block_count: int = 0
    text_block_count: int = 0
    table_block_count: int = 0
    low_content_block_count: int = 0
    char_count: int = 0
    warning_count: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def low_content_ratio(self) -> float:
        if self.block_count <= 0:
            return 0.0
        return self.low_content_block_count / self.block_count

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["low_content_ratio"] = self.low_content_ratio
        return payload


def stable_block_id(
    *,
    prefix: str,
    index: int,
    block_type: BlockType,
    text: str,
) -> str:
    """Build a deterministic block id for a parser output sequence."""

    digest = hashlib.sha1(
        f"{index}|{block_type.value}|{text}".encode()
    ).hexdigest()[:10]
    return f"{prefix}_B{index:04d}_{digest}"


def build_parse_quality_report(
    *,
    parser: str,
    blocks: list[DocumentBlock],
    warnings: list[str] | None = None,
) -> ParseQualityReport:
    """Summarize block-level parse quality."""

    warning_list = list(warnings or [])
    return ParseQualityReport(
        parser=parser,
        block_count=len(blocks),
        text_block_count=len(
            [
                block
                for block in blocks
                if block.block_type
                in {
                    BlockType.TITLE,
                    BlockType.ABSTRACT,
                    BlockType.HEADING,
                    BlockType.PARAGRAPH,
                    BlockType.LIST_ITEM,
                    BlockType.CODE,
                    BlockType.CAPTION,
                    BlockType.FIGURE_CAPTION,
                    BlockType.REFERENCE,
                    BlockType.FOOTNOTE,
                }
            ]
        ),
        table_block_count=len(
            [block for block in blocks if block.block_type == BlockType.TABLE]
        ),
        low_content_block_count=len(
            [block for block in blocks if len(block.text.split()) < 5]
        ),
        char_count=sum(len(block.text) for block in blocks),
        warning_count=len(warning_list),
        warnings=warning_list,
    )
