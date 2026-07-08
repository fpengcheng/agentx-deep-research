"""Caption binding for adjacent figure/table media blocks."""

from __future__ import annotations

import re
from dataclasses import replace

from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, LayoutType


class CaptionBinder:
    """Attach nearby caption metadata to table/image blocks without removing caption blocks."""

    max_distance: int = 2

    def bind(self, blocks: list[DocumentBlock]) -> tuple[list[DocumentBlock], dict]:
        resolved = list(blocks)
        events: list[dict] = []
        for index, block in enumerate(blocks):
            if block.block_type not in {BlockType.TABLE, BlockType.IMAGE}:
                continue
            caption_index = self._nearest_caption_index(blocks, index)
            if caption_index is None:
                continue
            caption = blocks[caption_index]
            relation = self._relation(block, caption)
            caption_text = (caption.text or "").strip()
            metadata = {
                **block.metadata,
                "caption.text": caption_text,
                "caption.block_id": caption.block_id,
                "caption.relation": relation,
                "caption.confidence": self._confidence(block, caption, index, caption_index),
            }
            if caption.positions:
                metadata["caption.position"] = [position.to_list() for position in caption.positions]
            table = block.table
            if table is not None and not table.caption and relation == "table_caption":
                table = replace(table, caption=caption_text)
            resolved[index] = replace(block, table=table, metadata=metadata)
            events.append(
                {
                    "block_id": block.block_id,
                    "caption_block_id": caption.block_id,
                    "relation": relation,
                    "confidence": metadata["caption.confidence"],
                }
            )
        return resolved, {"event_count": len(events), "events": events}

    def _nearest_caption_index(self, blocks: list[DocumentBlock], media_index: int) -> int | None:
        media = blocks[media_index]
        candidates: list[tuple[int, int]] = []
        for offset in range(1, self.max_distance + 1):
            for candidate_index in (media_index - offset, media_index + offset):
                if candidate_index < 0 or candidate_index >= len(blocks):
                    continue
                candidate = blocks[candidate_index]
                if not self._is_caption(candidate):
                    continue
                if media.page_num is not None and candidate.page_num is not None and media.page_num != candidate.page_num:
                    continue
                candidates.append((offset, candidate_index))
        if not candidates:
            return None
        return sorted(candidates, key=lambda item: (item[0], item[1] > media_index))[0][1]

    @staticmethod
    def _is_caption(block: DocumentBlock) -> bool:
        if block.block_type in {BlockType.CAPTION, BlockType.FIGURE_CAPTION}:
            return True
        if block.layout_type in {LayoutType.TABLE_CAPTION, LayoutType.FIGURE_CAPTION}:
            return True
        text = (block.text or "").strip()
        return bool(
            re.match(r"(?i)^(fig\.?|figure|table)\s*\d+", text)
            or re.match(r"^[图表]\s*[0-9一二三四五六七八九十]+", text)
        )

    @staticmethod
    def _relation(block: DocumentBlock, caption: DocumentBlock) -> str:
        if block.block_type == BlockType.TABLE or caption.layout_type == LayoutType.TABLE_CAPTION:
            return "table_caption"
        if block.block_type == BlockType.IMAGE or caption.block_type == BlockType.FIGURE_CAPTION:
            return "figure_caption"
        return "ambiguous_caption"

    @staticmethod
    def _confidence(
        block: DocumentBlock,
        caption: DocumentBlock,
        media_index: int,
        caption_index: int,
    ) -> str:
        if abs(media_index - caption_index) == 1 and (
            block.page_num is None or caption.page_num is None or block.page_num == caption.page_num
        ):
            return "high"
        return "medium"
