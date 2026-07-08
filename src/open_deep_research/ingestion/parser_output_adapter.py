"""Normalize heterogeneous parser outputs into ``DocumentBlock`` lists."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    Position,
)
from open_deep_research.ingestion.pdf_position_metadata import normalize_pdf_item_metadata

logger = logging.getLogger(__name__)


class ParserOutput(Protocol):
    @property
    def blocks(self) -> list[DocumentBlock]: ...

    @property
    def parser_name(self) -> str: ...

    @property
    def metadata(self) -> dict[str, Any]: ...


@dataclass
class GenericParserOutput:
    blocks: list[DocumentBlock]
    parser_name: str = "generic"
    metadata: dict[str, Any] = field(default_factory=dict)


class ParserOutputAdapter:
    """Adapter layer inspired by the parser normalization contract."""

    def __init__(self, *, enable_validation: bool = True) -> None:
        self.enable_validation = enable_validation

    def adapt(
        self,
        output: ParserOutput | list[dict[str, Any]] | list[DocumentBlock],
        *,
        document_id: str = "",
        source_url: str | None = None,
        parser_name_override: str | None = None,
    ) -> list[DocumentBlock]:
        if isinstance(output, list):
            if not output:
                return []
            if isinstance(output[0], DocumentBlock):
                blocks = self._normalize_existing_blocks(
                    output,
                    document_id=document_id,
                    source_url=source_url,
                )
                return self._validate(blocks) if self.enable_validation else blocks
            if isinstance(output[0], dict):
                blocks = self._from_dict_list(
                    output,
                    document_id=document_id,
                    source_url=source_url,
                    parser_name=parser_name_override or "dict_parser",
                )
                return self._validate(blocks) if self.enable_validation else blocks
            return []

        parser_name = parser_name_override or output.parser_name
        blocks = self._normalize_existing_blocks(
            output.blocks,
            document_id=document_id,
            source_url=source_url,
            parser_name=parser_name,
        )
        return self._validate(blocks) if self.enable_validation else blocks

    def _from_dict_list(
        self,
        items: list[dict[str, Any]],
        *,
        document_id: str,
        source_url: str | None,
        parser_name: str,
    ) -> list[DocumentBlock]:
        blocks: list[DocumentBlock] = []
        for item in items:
            item = normalize_pdf_item_metadata(item)
            block = DocumentBlock.from_parser_item(item, document_id, parser_name)
            if source_url and not block.source_url:
                block.source_url = source_url
            blocks.append(block)
        return blocks

    def _normalize_existing_blocks(
        self,
        blocks: list[DocumentBlock],
        *,
        document_id: str,
        source_url: str | None,
        parser_name: str | None = None,
    ) -> list[DocumentBlock]:
        normalized: list[DocumentBlock] = []
        for block in blocks:
            if document_id and not block.document_id:
                block.document_id = document_id
            if source_url and not block.source_url:
                block.source_url = source_url
            if parser_name and (not block.parser_name or block.parser_name == "unknown"):
                block.parser_name = parser_name
            if block.layout_type in {LayoutType.FIGURE, LayoutType.FIGURE_CAPTION}:
                block.block_type = BlockType.IMAGE
            elif block.layout_type in {LayoutType.TABLE, LayoutType.TABLE_CAPTION}:
                block.block_type = BlockType.TABLE
            elif block.layout_type == LayoutType.EQUATION:
                block.block_type = BlockType.EQUATION
            elif block.block_type == BlockType.TEXT and block.image_ref and not block.text.strip():
                block.block_type = BlockType.IMAGE
            normalized.append(block)
        return normalized

    def _validate(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        valid: list[DocumentBlock] = []
        for index, block in enumerate(blocks):
            if not block.text and block.block_type == BlockType.TEXT and not block.image_ref:
                logger.debug("Skipping empty parser block at index %s", index)
                continue
            if block.page_num is not None and block.page_num < 1:
                block.page_num = None
            valid.append(block)
        return valid

    @staticmethod
    def extract_from_position_tagged_text(
        text: str,
        document_id: str,
        *,
        parser_name: str = "pdf_parser",
        source_url: str | None = None,
    ) -> list[DocumentBlock]:
        pattern = re.compile(
            r"@@(\d+(?:-\d+)?)\t([0-9.]+)\t([0-9.]+)\t([0-9.]+)\t([0-9.]+)##(.+?)(?=@@|\Z)",
            re.DOTALL,
        )
        blocks: list[DocumentBlock] = []
        for match_index, match in enumerate(pattern.finditer(text)):
            page_part = match.group(1)
            page_num = int(page_part.split("-")[0])
            x0, x1, top, bottom = map(
                float,
                [match.group(2), match.group(3), match.group(4), match.group(5)],
            )
            content = match.group(6).strip()
            if not content:
                continue
            blocks.append(
                DocumentBlock(
                    block_id=f"{document_id}_POS_{match_index:04d}",
                    block_type=BlockType.TEXT,
                    text=content,
                    document_id=document_id,
                    source_url=source_url,
                    page_num=page_num,
                    positions=[
                        Position(
                            page_num=page_num,
                            x0=x0,
                            x1=x1,
                            top=top,
                            bottom=bottom,
                        )
                    ],
                    parser_name=parser_name,
                )
            )
        return blocks


def get_parser_adapter(config: dict[str, Any] | None = None) -> ParserOutputAdapter:
    enable_validation = bool((config or {}).get("parser_validation", True))
    return ParserOutputAdapter(enable_validation=enable_validation)
