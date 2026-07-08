from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore


def test_search_chunks_fts_handles_cjk_and_ascii_mixed_ocr_text(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(
        DocumentRecord(
            document_id="DOC_cjk",
            title="OCR notes",
            fetched_at="2026-07-07T00:00:00Z",
            content_hash="hash",
            parser_version="test",
            citation_safe=True,
        )
    )
    store.write_chunks(
        [
            EvidenceChunkRecord(
                chunk_id="DOC_cjk_C0001",
                document_id="DOC_cjk",
                text="NO. Date\n\n②中国加入WTD原因",
                token_count=8,
                chunk_hash="chunk-hash",
                created_at="2026-07-07T00:00:00Z",
                metadata={"image_count": 1},
            )
        ]
    )

    matches = store.search_chunks_fts("中国加入WTD原因", limit=5)

    assert [match["chunk"].chunk_id for match in matches] == ["DOC_cjk_C0001"]


def test_search_chunks_fts_uses_retrieval_text_not_only_display_text(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(
        DocumentRecord(
            document_id="DOC_retrieval_text",
            title="Retrieval text notes",
            fetched_at="2026-07-07T00:00:00Z",
            content_hash="hash-retrieval-text",
            parser_version="test",
            citation_safe=True,
        )
    )
    store.write_chunks(
        [
            EvidenceChunkRecord(
                chunk_id="DOC_retrieval_text_C0001",
                document_id="DOC_retrieval_text",
                text="The visible evidence text intentionally omits the target term.",
                token_count=9,
                chunk_hash="chunk-hash-retrieval-text",
                created_at="2026-07-07T00:00:00Z",
                metadata={
                    "retrieval_text": {
                        "fts_text": "abstract summary 摘要 semanticneedle",
                    }
                },
            )
        ]
    )

    matches = store.search_chunks_fts("semanticneedle", limit=5)

    assert [match["chunk"].chunk_id for match in matches] == [
        "DOC_retrieval_text_C0001"
    ]
    assert "semanticneedle" not in matches[0]["chunk"].text


def test_search_chunks_fts_v2_weights_important_field_above_plain_content(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(
        DocumentRecord(
            document_id="DOC_weighted",
            title="Weighted search notes",
            fetched_at="2026-07-07T00:00:00Z",
            content_hash="hash-weighted",
            parser_version="test",
            citation_safe=True,
        )
    )
    important_chunk = EvidenceChunkRecord(
        chunk_id="DOC_weighted_C0001",
        document_id="DOC_weighted",
        text="Visible text does not contain the ranking target.",
        token_count=8,
        chunk_hash="chunk-hash-important",
        created_at="2026-07-07T00:00:00Z",
        metadata={
            "retrieval_text": {
                "important_terms": ["rankneedle"],
                "token_features": {"important_tks": ["rankneedle"]},
            }
        },
    )
    content_chunk = EvidenceChunkRecord(
        chunk_id="DOC_weighted_C0002",
        document_id="DOC_weighted",
        text="rankneedle appears only as ordinary content.",
        token_count=6,
        chunk_hash="chunk-hash-content",
        created_at="2026-07-07T00:00:00Z",
    )
    store.write_chunks([content_chunk, important_chunk])

    matches = store.search_chunks_fts("rankneedle", limit=2)

    assert [match["chunk"].chunk_id for match in matches] == [
        "DOC_weighted_C0001",
        "DOC_weighted_C0002",
    ]
