"""Block type/layout normalization."""

from __future__ import annotations

from dataclasses import replace

from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, LayoutType
from open_deep_research.ingestion.normalization.schemas import NormalizedVisualPayload


class TypeNormalizer:
    """Record normalized semantic type without breaking existing BlockType enum users."""

    def normalize_block(self, block: DocumentBlock) -> tuple[DocumentBlock, dict]:
        visual = NormalizedVisualPayload.from_metadata(block.metadata)
        normalized_type = self._normalized_type(block, visual)
        normalized_layout = self._normalized_layout(block)
        metadata = {
            **block.metadata,
            "normalization.block_type": normalized_type,
            "normalization.layout_type": normalized_layout,
        }
        return replace(block, metadata=metadata), {
            "status": "normalized",
            "block_type": normalized_type,
            "layout_type": normalized_layout,
        }

    @staticmethod
    def _normalized_type(block: DocumentBlock, visual: NormalizedVisualPayload | None) -> str:
        if visual and visual.visual_kind == "chart":
            return "chart"
        if visual and visual.visual_kind == "page":
            return "page"
        if block.block_type == BlockType.TABLE:
            return "table"
        if block.block_type == BlockType.IMAGE:
            return visual.visual_kind if visual and visual.visual_kind != "unknown" else "image"
        if block.block_type == BlockType.FIGURE_CAPTION:
            return "caption"
        if block.block_type == BlockType.CAPTION:
            return "caption"
        if block.block_type == BlockType.TEXT:
            return "paragraph"
        return block.block_type.value

    @staticmethod
    def _normalized_layout(block: DocumentBlock) -> str:
        if block.layout_type != LayoutType.UNKNOWN:
            return block.layout_type.value
        if block.block_type == BlockType.TABLE:
            return "table"
        if block.block_type == BlockType.IMAGE:
            return "figure"
        if block.block_type in {BlockType.CAPTION, BlockType.FIGURE_CAPTION}:
            return "caption"
        return "text"
