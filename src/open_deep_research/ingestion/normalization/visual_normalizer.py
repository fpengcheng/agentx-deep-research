"""Visual payload normalization for media blocks."""

from __future__ import annotations

from dataclasses import replace

from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock
from open_deep_research.ingestion.normalization.schemas import NormalizedVisualPayload


class VisualPayloadNormalizer:
    """Normalize VLM media payloads into stable metadata fields."""

    def normalize_block(self, block: DocumentBlock) -> tuple[DocumentBlock, dict]:
        visual = NormalizedVisualPayload.from_metadata(block.metadata)
        if visual is None:
            return block, {"status": "skipped", "reason": "missing_visual_payload"}

        metadata = {
            **block.metadata,
            **visual.to_metadata(),
            "normalization.visual.normalized": True,
        }
        if visual.provider:
            metadata.setdefault("media.provider", visual.provider)
        if visual.model:
            metadata.setdefault("media.model", visual.model)
        if visual.image_source:
            metadata.setdefault("media.image_source", visual.image_source)

        block_type = block.block_type
        if block_type == BlockType.IMAGE and visual.visual_kind == "table":
            metadata.setdefault("normalization.visual.detected_table_in_image", True)
        if block_type == BlockType.IMAGE and visual.visual_kind == "chart":
            metadata.setdefault("normalization.visual.detected_chart", True)

        return replace(block, metadata=metadata), {
            "status": "normalized",
            "visual_kind": visual.visual_kind,
            "confidence": visual.confidence,
        }
