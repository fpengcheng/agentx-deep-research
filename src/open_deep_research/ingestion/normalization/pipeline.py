"""Strong block normalization pipeline."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from open_deep_research.ingestion.document_blocks import DocumentBlock
from open_deep_research.ingestion.normalization.caption_binder import CaptionBinder
from open_deep_research.ingestion.normalization.position_normalizer import PositionNormalizer
from open_deep_research.ingestion.normalization.quality import QualityAnnotator
from open_deep_research.ingestion.normalization.table_normalizer import TableNormalizer
from open_deep_research.ingestion.normalization.text_normalizer import TextNormalizer
from open_deep_research.ingestion.normalization.type_normalizer import TypeNormalizer
from open_deep_research.ingestion.normalization.visual_normalizer import VisualPayloadNormalizer


@dataclass
class NormalizationResult:
    """Result of strong normalization."""

    blocks: list[DocumentBlock]
    trace: dict[str, Any]


class StrongNormalizationPipeline:
    """Normalize parser output into a stable chunk-facing block contract."""

    version = "agentx_strong_normalization_v1"

    def __init__(
        self,
        *,
        type_normalizer: TypeNormalizer | None = None,
        text_normalizer: TextNormalizer | None = None,
        position_normalizer: PositionNormalizer | None = None,
        visual_normalizer: VisualPayloadNormalizer | None = None,
        table_normalizer: TableNormalizer | None = None,
        caption_binder: CaptionBinder | None = None,
        quality_annotator: QualityAnnotator | None = None,
    ) -> None:
        self.type_normalizer = type_normalizer or TypeNormalizer()
        self.text_normalizer = text_normalizer or TextNormalizer()
        self.position_normalizer = position_normalizer or PositionNormalizer()
        self.visual_normalizer = visual_normalizer or VisualPayloadNormalizer()
        self.table_normalizer = table_normalizer or TableNormalizer()
        self.caption_binder = caption_binder or CaptionBinder()
        self.quality_annotator = quality_annotator or QualityAnnotator()

    def normalize(
        self,
        blocks: list[DocumentBlock],
        *,
        document_id: str | None = None,
        source_url: str | None = None,
        parser_name: str | None = None,
    ) -> NormalizationResult:
        normalized: list[DocumentBlock] = []
        visual_events: list[dict[str, Any]] = []
        table_events: list[dict[str, Any]] = []
        type_events: list[dict[str, Any]] = []
        text_events: list[dict[str, Any]] = []
        position_events: list[dict[str, Any]] = []
        quality_events: list[dict[str, Any]] = []

        for block in blocks:
            current, text_event = self.text_normalizer.normalize_block(block)
            if text_event.get("changed") or text_event.get("warnings"):
                text_events.append({"block_id": block.block_id, **text_event})

            current, type_event = self.type_normalizer.normalize_block(current)
            type_events.append({"block_id": block.block_id, **type_event})

            current, visual_event = self.visual_normalizer.normalize_block(current)
            if visual_event.get("status") == "normalized":
                visual_events.append({"block_id": block.block_id, **visual_event})

            current, table_event = self.table_normalizer.normalize_block(current)
            if table_event.get("status") == "normalized":
                table_events.append({"block_id": block.block_id, **table_event})

            current, position_event = self.position_normalizer.normalize_block(current)
            if position_event.get("quality") != "none":
                position_events.append({"block_id": block.block_id, **position_event})

            quality = self.quality_annotator.annotate(current)
            metadata = {
                **current.metadata,
                "normalization.version": self.version,
                "normalization.pipeline": self.version,
                "normalization.quality": quality.to_dict(),
                "normalization.warnings": list(quality.warnings),
                "should_index": quality.should_index,
                "should_cite": quality.should_cite,
                "position.quality": quality.position_quality,
            }
            quality_events.append(
                {
                    "block_id": current.block_id,
                    "should_index": quality.should_index,
                    "should_cite": quality.should_cite,
                    "warnings": list(quality.warnings),
                }
            )
            normalized.append(replace(current, metadata=metadata))

        normalized, caption_trace = self.caption_binder.bind(normalized)
        trace = {
            "version": self.version,
            "document_id": document_id,
            "source_url": source_url,
            "parser_name": parser_name,
            "block_count": len(blocks),
            "type_event_count": len(type_events),
            "text_event_count": len(text_events),
            "position_event_count": len(position_events),
            "visual_event_count": len(visual_events),
            "table_event_count": len(table_events),
            "caption_event_count": int(caption_trace.get("event_count") or 0),
            "type_events": type_events,
            "text_events": text_events,
            "position_events": position_events,
            "visual_events": visual_events,
            "table_events": table_events,
            "caption_events": caption_trace.get("events") or [],
            "quality_events": quality_events,
        }
        return NormalizationResult(blocks=normalized, trace=trace)
