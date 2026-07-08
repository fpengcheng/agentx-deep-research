"""Block quality annotations produced by the strong normalization layer."""

from __future__ import annotations

from open_deep_research.ingestion.document_blocks import DocumentBlock
from open_deep_research.ingestion.normalization.schemas import (
    NormalizedBlockQuality,
    NormalizedVisualPayload,
)


class QualityAnnotator:
    """Assign conservative quality flags for normalized blocks."""

    def annotate(self, block: DocumentBlock) -> NormalizedBlockQuality:
        warnings: list[str] = []
        text = block.text or ""
        visual = NormalizedVisualPayload.from_metadata(block.metadata)

        text_quality = "high" if len(text.strip()) >= 40 else "medium"
        if block.is_garbled or "\ufffd" in text:
            text_quality = "low"
            warnings.append("garbled_text")

        structure_quality = "medium"
        if block.table is not None:
            structure_quality = "high" if block.table.rows and block.table.columns else "medium"
            if not block.table.rows:
                warnings.append("table_without_rows")

        visual_quality = "none"
        if visual is not None:
            visual_quality = visual.confidence
            if visual.confidence == "low":
                warnings.append("low_confidence_visual_payload")

        position_quality = "high" if block.positions else "medium" if block.page_num is not None else "none"

        should_index = not block.is_garbled or bool(visual and visual.transcribed_text)
        should_cite = should_index and not (visual and visual.confidence == "low" and len(text.strip()) < 20)
        return NormalizedBlockQuality(
            text_quality=text_quality,
            structure_quality=structure_quality,
            visual_quality=visual_quality,
            position_quality=position_quality,
            is_garbled=block.is_garbled,
            should_index=should_index,
            should_cite=should_cite,
            warnings=warnings,
        )
