from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    TableBlock,
)
from open_deep_research.ingestion.normalization.caption_binder import CaptionBinder


def test_caption_binder_attaches_table_caption_to_adjacent_table():
    blocks = [
        DocumentBlock(
            block_id="cap1",
            block_type=BlockType.CAPTION,
            layout_type=LayoutType.TABLE_CAPTION,
            text="Table 1. Revenue metrics",
            page_num=1,
        ),
        DocumentBlock(
            block_id="tbl1",
            block_type=BlockType.TABLE,
            text="Metric Value",
            page_num=1,
            table=TableBlock(),
        ),
    ]

    normalized, trace = CaptionBinder().bind(blocks)

    table = normalized[1]
    assert trace["event_count"] == 1
    assert table.metadata["caption.text"] == "Table 1. Revenue metrics"
    assert table.metadata["caption.block_id"] == "cap1"
    assert table.metadata["caption.relation"] == "table_caption"
    assert table.table.caption == "Table 1. Revenue metrics"
