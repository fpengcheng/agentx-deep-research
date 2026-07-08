from open_deep_research.ingestion import (
    BlockType,
    ChunkConfig,
    ChunkerRouter,
    ChunkerRouterConfig,
    ChunkMethod,
    DocumentBlock,
    TableBlock,
    TitleHierarchyChunker,
)


def _paragraph(block_id: str, text: str, *, section_path: list[str] | None = None) -> DocumentBlock:
    return DocumentBlock(
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        text=text,
        document_id="DOC_ROUTER",
        section_path=section_path or [],
    )


def test_chunker_router_auto_selects_title_hierarchy_for_sectioned_blocks():
    blocks = [
        _paragraph("B1", "The introduction establishes the problem.", section_path=["Introduction"]),
        _paragraph("B2", "The approach describes the retrieval pipeline.", section_path=["Approach"]),
        _paragraph("B3", "The evaluation compares baseline and upgraded retrieval.", section_path=["Evaluation"]),
    ]
    router = ChunkerRouter(
        ChunkerRouterConfig(
            method=ChunkMethod.AUTO,
            token_config=ChunkConfig(target_tokens=40, min_tokens=4, max_tokens=60),
        )
    )

    assert router.resolve_method(blocks=blocks) == ChunkMethod.TITLE_HIERARCHY
    chunks = router.chunk_blocks(document_id="DOC_ROUTER", blocks=blocks, metadata={"document_type": "pdf"})

    assert len(chunks) == 3
    assert all(chunk.metadata["chunk_method"] == "title_hierarchy" for chunk in chunks)
    assert [chunk.metadata["section_path"] for chunk in chunks] == [
        ["Introduction"],
        ["Approach"],
        ["Evaluation"],
    ]


def test_title_hierarchy_chunker_injects_heading_when_only_section_path_exists():
    chunker = TitleHierarchyChunker(
        token_config=ChunkConfig(target_tokens=50, min_tokens=4, max_tokens=80),
    )
    blocks = [
        _paragraph(
            "B1",
            "The method routes candidate documents into a more stable chunking plan.",
            section_path=["Method"],
        ),
        _paragraph(
            "B2",
            "This keeps section context visible to retrieval without rebuilding the full pipeline.",
            section_path=["Method"],
        ),
        _paragraph(
            "B3",
            "The results section validates the fallback behavior.",
            section_path=["Results"],
        ),
    ]

    chunks = chunker.chunk_blocks(document_id="DOC_ROUTER", blocks=blocks, metadata={"content_type": "text/html"})

    assert len(chunks) == 2
    assert chunks[0].text.startswith("Method")
    assert chunks[0].metadata["section_path"] == ["Method"]
    assert chunks[1].metadata["section_path"] == ["Results"]


def test_title_hierarchy_chunker_falls_back_to_token_when_structure_is_missing():
    chunker = TitleHierarchyChunker(
        token_config=ChunkConfig(target_tokens=20, min_tokens=4, max_tokens=30),
        min_title_blocks=2,
    )
    blocks = [
        _paragraph("B1", "A plain note without headings or section metadata."),
        _paragraph("B2", "Another plain paragraph that should stay on token chunking."),
    ]

    chunks = chunker.chunk_blocks(document_id="DOC_ROUTER", blocks=blocks, metadata=None)

    assert chunks
    assert all(chunk.metadata["chunk_method"] == "token" for chunk in chunks)


def test_chunker_router_table_row_expands_structured_table_rows():
    blocks = [
        DocumentBlock(
            block_id="T1",
            block_type=BlockType.TABLE,
            text="| Metric | Value |\n|---|---|\n| Recall@10 | 0.78 |\n| MRR@10 | 0.74 |",
            document_id="DOC_TABLE",
            section_path=["Results"],
            table=TableBlock(
                header_rows=[["Metric", "Value"]],
                rows=[["Recall@10", "0.78"], ["MRR@10", "0.74"]],
                columns=["Metric", "Value"],
            ),
        )
    ]
    router = ChunkerRouter(
        ChunkerRouterConfig(
            method=ChunkMethod.TABLE_ROW,
            token_config=ChunkConfig(target_tokens=40, min_tokens=4, max_tokens=60),
        )
    )

    chunks = router.chunk_blocks(
        document_id="DOC_TABLE",
        blocks=blocks,
        metadata={"document_type": "spreadsheet"},
    )

    assert len(chunks) == 2
    assert chunks[0].text == "Metric: Recall@10; Value: 0.78"
    assert chunks[1].metadata["row_index"] == 1
    assert all(chunk.metadata["chunk_method"] == "table_row" for chunk in chunks)


def test_chunker_router_can_add_parent_child_structure_for_token_chunks():
    blocks = [
        _paragraph(
            "B1",
            "The first evidence paragraph explains the retrieval baseline and setup.",
            section_path=["Results"],
        ),
        _paragraph(
            "B2",
            "The second evidence paragraph explains the improved retrieval outcome and error cases.",
            section_path=["Results"],
        ),
    ]
    router = ChunkerRouter(
        ChunkerRouterConfig(
            method=ChunkMethod.TOKEN,
            token_config=ChunkConfig(target_tokens=8, min_tokens=4, max_tokens=12),
            enable_parent_child_chunks=True,
        )
    )

    chunks = router.chunk_blocks(
        document_id="DOC_ROUTER",
        blocks=blocks,
        metadata={"document_type": "text/plain"},
    )

    parents = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "parent"]
    children = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "child"]

    assert len(parents) == 1
    assert len(children) >= 2
    assert parents[0].metadata["child_chunk_ids"]
    assert all(child.metadata.get("parent_chunk_id") == parents[0].chunk_id for child in children)


def test_chunker_router_splits_oversized_plain_text_block():
    oversized_text = " ".join(f"token{index}" for index in range(2500))
    blocks = [
        _paragraph(
            "B_BIG",
            oversized_text,
            section_path=["Plain text listing"],
        )
    ]
    router = ChunkerRouter(
        ChunkerRouterConfig(
            method=ChunkMethod.TOKEN,
            token_config=ChunkConfig(
                target_tokens=200,
                min_tokens=20,
                max_tokens=300,
                max_chars=12000,
            ),
        )
    )

    chunks = router.chunk_blocks(
        document_id="DOC_ROUTER",
        blocks=blocks,
        metadata={"content_type": "text/plain"},
    )

    assert len(chunks) > 1
    assert max(len(chunk.text) for chunk in chunks) <= 12000
    assert any(
        item == "B_BIG"
        for chunk in chunks
        for item in chunk.metadata.get("block_ids", [])
    )
