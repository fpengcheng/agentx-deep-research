from open_deep_research.ingestion import BlockType, DocumentBlock
from open_deep_research.ingestion.chunker import ChunkConfig, TextChunker


def test_document_blocks_flow_into_chunk_metadata():
    blocks = [
        DocumentBlock(
            block_id="B_HEADING",
            block_type=BlockType.HEADING,
            text="# Evidence Trace",
            section_path=["Evidence Trace"],
            char_start=0,
            char_end=16,
        ),
        DocumentBlock(
            block_id="B_PARAGRAPH",
            block_type=BlockType.PARAGRAPH,
            text="DocumentBlock metadata should flow into evidence chunks.",
            section_path=["Evidence Trace"],
            char_start=18,
            char_end=75,
        ),
        DocumentBlock(
            block_id="B_TABLE",
            block_type=BlockType.TABLE,
            text="| Stage | Status |\n|---|---|\n| Chunking | Preserved |",
            section_path=["Evidence Trace"],
            page_num=4,
            char_start=77,
            char_end=132,
        ),
    ]
    chunker = TextChunker(
        ChunkConfig(target_tokens=120, overlap_tokens=0, min_tokens=5),
    )

    chunks = chunker.chunk_blocks(document_id="DOC_BLOCKS", blocks=blocks)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.section_title == "Evidence Trace"
    assert chunk.page_num == 4
    assert chunk.metadata["block_ids"] == ["B_HEADING", "B_PARAGRAPH", "B_TABLE"]
    assert chunk.metadata["section_path"] == ["Evidence Trace"]
    assert chunk.metadata["table_count"] == 1
    assert chunk.metadata["page_range"] == [4, 4]
    assert "table" in chunk.metadata["block_types"]
