from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, TableBlock
from open_deep_research.ingestion.normalization.table_normalizer import (
    TableNormalizer,
    parse_html_table,
    parse_markdown_table,
)


def test_parse_markdown_table_extracts_header_and_rows():
    rows = parse_markdown_table("| Metric | Value |\n| --- | --- |\n| Revenue | 20 |")

    assert rows == [["Metric", "Value"], ["Revenue", "20"]]


def test_parse_html_table_extracts_cells():
    rows = parse_html_table("<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>")

    assert rows == [["A", "B"], ["1", "2"]]


def test_table_normalizer_fills_rows_from_markdown():
    block = DocumentBlock(
        block_id="tbl1",
        block_type=BlockType.TABLE,
        text="table",
        table=TableBlock(markdown="| Metric | Value |\n| --- | --- |\n| Revenue | 20 |"),
    )

    normalized, event = TableNormalizer().normalize_block(block)

    assert event["status"] == "normalized"
    assert normalized.table.columns == ["Metric", "Value"]
    assert normalized.table.rows == [["Revenue", "20"]]
    assert normalized.metadata["table.normalized"] is True
    assert normalized.metadata["table.source"] == "markdown"


def test_table_normalizer_uses_vlm_markdown_when_parser_structure_missing():
    block = DocumentBlock(
        block_id="tbl1",
        block_type=BlockType.TABLE,
        text="table",
        table=TableBlock(),
        metadata={
            "media.visual_payload": {
                "visual_kind": "table",
                "markdown_table": "| Metric | Value |\n| --- | --- |\n| Revenue | 20 |",
                "confidence": "high",
            }
        },
    )

    normalized, event = TableNormalizer().normalize_block(block)

    assert event["source"] == "vlm"
    assert normalized.table.columns == ["Metric", "Value"]
    assert normalized.table.rows == [["Revenue", "20"]]
    assert normalized.metadata["table.confidence"] == "high"
