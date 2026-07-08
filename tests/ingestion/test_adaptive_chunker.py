from open_deep_research.ingestion import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    BlockType,
    DocumentBlock,
)


def _paragraph_block(block_id: str, text: str, *, page_num: int) -> DocumentBlock:
    return DocumentBlock(
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        text=text,
        section_path=["Results"],
        page_num=page_num,
    )


def test_adaptive_chunker_adds_parent_child_page_and_sentence_window_metadata():
    blocks = [
        DocumentBlock(
            block_id="B_HEAD",
            block_type=BlockType.HEADING,
            text="# Results",
            section_path=["Results"],
            page_num=1,
        ),
        _paragraph_block(
            "B_P1",
            (
                "First sentence supports the result. Second sentence adds context. "
                "Third sentence gives measurable details."
            ),
            page_num=1,
        ),
        DocumentBlock(
            block_id="B_TABLE",
            block_type=BlockType.TABLE,
            text="| Metric | Value |\n|---|---|\n| Recall@10 | 0.78 |",
            section_path=["Results"],
            page_num=2,
        ),
        _paragraph_block(
            "B_P2",
            (
                "Fourth sentence explains the table. Fifth sentence describes limitations. "
                "Sixth sentence points to verification."
            ),
            page_num=2,
        ),
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=22,
            child_min_tokens=8,
            child_max_tokens=40,
            enable_parent_child_chunks=True,
            enable_sentence_window_metadata=True,
            enable_table_aware_chunking=True,
        )
    )

    chunks = chunker.chunk_blocks(
        document_id="DOC_ADAPT",
        blocks=blocks,
        metadata={"content_type": "text/html", "parse_quality": {"table_block_count": 1}},
    )
    parents = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "parent"]
    children = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "child"]

    assert parents
    assert children
    assert parents[0].metadata["should_cite"] is False
    assert parents[0].metadata["child_chunk_ids"]
    assert parents[0].metadata["page_range"] == [1, 2]
    assert all(child.metadata.get("parent_chunk_id") for child in children)
    assert any(child.metadata.get("table_count", 0) >= 1 for child in children)
    assert any(
        child.metadata.get("prev_sentence_window") or child.metadata.get("next_sentence_window")
        for child in children
    )
    assert all(child.metadata["quality"]["size_compliance"] > 0 for child in children)
    assert all(child.metadata["retrieval_role"] == "claim_evidence" for child in children)
