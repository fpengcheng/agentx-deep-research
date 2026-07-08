"""Strong normalization layer for parser blocks before cleaning and chunking."""

from open_deep_research.ingestion.normalization.pipeline import (
    NormalizationResult,
    StrongNormalizationPipeline,
)
from open_deep_research.ingestion.normalization.position_normalizer import PositionNormalizer
from open_deep_research.ingestion.normalization.schemas import (
    NormalizedBlockQuality,
    NormalizedTablePayload,
    NormalizedVisualPayload,
)
from open_deep_research.ingestion.normalization.table_normalizer import TableNormalizer
from open_deep_research.ingestion.normalization.text_normalizer import TextNormalizer
from open_deep_research.ingestion.normalization.type_normalizer import TypeNormalizer
from open_deep_research.ingestion.normalization.visual_normalizer import VisualPayloadNormalizer

__all__ = [
    "NormalizationResult",
    "NormalizedBlockQuality",
    "NormalizedTablePayload",
    "NormalizedVisualPayload",
    "PositionNormalizer",
    "StrongNormalizationPipeline",
    "TableNormalizer",
    "TextNormalizer",
    "TypeNormalizer",
    "VisualPayloadNormalizer",
]
