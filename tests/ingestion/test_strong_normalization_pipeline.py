from open_deep_research.ingestion.chunker import TextChunker
from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, TableBlock
from open_deep_research.ingestion.media_enhancer import VISUAL_FIGURE_PARSE_PROFILE
from open_deep_research.ingestion.normalization import StrongNormalizationPipeline


def test_strong_normalization_pipeline_populates_visual_table_caption_quality_metadata():
    blocks = [
        DocumentBlock(
            block_id="cap1",
            block_type=BlockType.CAPTION,
            text="Table 1. Revenue metrics",
        ),
        DocumentBlock(
            block_id="tbl1",
            block_type=BlockType.TABLE,
            text="Metric Value",
            table=TableBlock(),
            metadata={
                "media.visual_payload": {
                    "visual_kind": "table",
                    "transcribed_text": "Metric Value Revenue 20",
                    "markdown_table": "| Metric | Value |\n| --- | --- |\n| Revenue | 20 |",
                    "visible_text": ["Metric", "Value", "Revenue", "20"],
                    "data_points": ["Revenue=20"],
                    "confidence": "high",
                },
                "media_enhancement_prompt_profile": VISUAL_FIGURE_PARSE_PROFILE,
            },
        ),
    ]

    result = StrongNormalizationPipeline().normalize(blocks, document_id="DOC1")
    table = result.blocks[1]

    assert result.trace["table_event_count"] == 1
    assert result.trace["caption_event_count"] == 1
    assert table.metadata["media.visual_kind"] == "table"
    assert table.metadata["normalization.block_type"] == "table"
    assert table.metadata["normalization.layout_type"] == "table"
    assert table.metadata["normalization.text.normalized"] is False
    assert table.metadata["table.columns"] == ["Metric", "Value"]
    assert table.metadata["caption.text"] == "Table 1. Revenue metrics"
    assert table.metadata["normalization.quality"]["visual_quality"] == "high"
    assert table.metadata["should_index"] is True
    assert result.trace["type_event_count"] == 2


def test_chunker_propagates_normalized_visual_table_metadata():
    blocks = [
        DocumentBlock(
            block_id="tbl1",
            block_type=BlockType.TABLE,
            text="| Metric | Value |\n| --- | --- |\n| Revenue | 20 |\n\nRevenue=20",
            table=TableBlock(
                markdown="| Metric | Value |\n| --- | --- |\n| Revenue | 20 |",
            ),
            metadata={
                "media.visual_payload": {
                    "visual_kind": "table",
                    "transcribed_text": "Metric Value Revenue 20",
                    "markdown_table": "| Metric | Value |\n| --- | --- |\n| Revenue | 20 |",
                    "visible_text": ["Revenue"],
                    "data_points": ["Revenue=20"],
                    "confidence": "high",
                },
                "media_enhancement_prompt_profile": VISUAL_FIGURE_PARSE_PROFILE,
            },
        )
    ]
    normalized = StrongNormalizationPipeline().normalize(blocks).blocks

    chunks = TextChunker().chunk_blocks(
        document_id="DOC1",
        blocks=normalized,
        metadata={"preserve_media_chunks": True},
    )

    metadata = chunks[0].metadata
    assert metadata["has_visual"] is True
    assert metadata["visual_kinds"] == ["table"]
    assert metadata["visual_payloads"][0]["data_points"] == ["Revenue=20"]
    assert metadata["visible_text"] == ["Revenue"]
    assert metadata["visual_data_points"] == ["Revenue=20"]
    assert metadata["table_columns"] == [["Metric", "Value"]]
    assert metadata["media_prompt_profiles"] == [VISUAL_FIGURE_PARSE_PROFILE]
