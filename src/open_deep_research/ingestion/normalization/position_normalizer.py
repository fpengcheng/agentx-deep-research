"""Position metadata normalization for parser blocks."""

from __future__ import annotations

from dataclasses import replace

from open_deep_research.ingestion.document_blocks import DocumentBlock


class PositionNormalizer:
    """Expose stable position metadata for chunking and frontend trace."""

    def normalize_block(self, block: DocumentBlock) -> tuple[DocumentBlock, dict]:
        quality = self._quality(block)
        metadata = {
            **block.metadata,
            "position.quality": quality,
        }
        if block.positions:
            metadata.setdefault("position.source", "parser_positions")
            metadata.setdefault("position.coordinate_space", "pdf_page_points")
            metadata.setdefault("positions", [position.to_list() for position in block.positions])
            pages = [position.page_num for position in block.positions]
            if pages:
                metadata.setdefault("page_range", [min(pages), max(pages)])
        elif block.bbox is not None:
            metadata.setdefault("position.source", "parser_bbox")
            metadata.setdefault("position.coordinate_space", "pdf_page_points")
            metadata.setdefault(
                "positions",
                [[block.bbox.page_num, block.bbox.x0, block.bbox.x1, block.bbox.top, block.bbox.bottom]],
            )
            metadata.setdefault("page_range", [block.bbox.page_num, block.bbox.page_num])
        elif block.page_num is not None:
            metadata.setdefault("position.source", "page_num")
            metadata.setdefault("page_range", [block.page_num, block.page_num])
        return replace(block, metadata=metadata), {"status": "normalized", "quality": quality}

    @staticmethod
    def _quality(block: DocumentBlock) -> str:
        if block.positions:
            return "high"
        if block.bbox is not None:
            return "medium"
        if block.page_num is not None:
            return "low"
        return "none"
