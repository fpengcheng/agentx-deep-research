from open_deep_research.configuration import Configuration
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.retrieval import HybridChunkRetriever, RetrievalRankingProfile


def _document(
    document_id: str,
    *,
    metadata: dict | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family="official_doc",
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        metadata=metadata or {},
    )


def _chunk(
    chunk_id: str,
    document_id: str,
    text: str,
    *,
    section_title: str | None = None,
    metadata: dict | None = None,
) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        section_title=section_title,
        token_count=len(text.split()),
        chunk_hash=f"hash-{chunk_id}",
        created_at="2026-06-08T00:00:00+00:00",
        metadata=metadata or {},
    )


def test_hybrid_retriever_toc_enhance_adds_matching_section_from_top_document(tmp_path):
    benchmark_chunk = _chunk(
        "CHUNK_BENCHMARK",
        "DOC_TOC",
        "Results show a 30 percent improvement over the baseline retrieval run.",
        section_title="Benchmark Results",
        metadata={"section_path": ["Introduction", "Benchmark Results"]},
    )
    intro_chunk = _chunk(
        "CHUNK_INTRO",
        "DOC_TOC",
        "This protocol overview explains the architecture and retrieval pipeline.",
        section_title="Introduction",
        metadata={"section_path": ["Introduction"]},
    )
    document = _document(
        "DOC_TOC",
        metadata={
            "toc_entries": [
                {
                    "title": "Introduction",
                    "level": 1,
                    "section_path": ["Introduction"],
                    "chunk_ids": ["CHUNK_INTRO"],
                },
                {
                    "title": "Benchmark Results",
                    "level": 2,
                    "section_path": ["Introduction", "Benchmark Results"],
                    "chunk_ids": ["CHUNK_BENCHMARK"],
                },
            ]
        },
    )
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(document)
    store.write_chunks([intro_chunk, benchmark_chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "retrieval_ranking_profile": RetrievalRankingProfile.FTS_ONLY.value,
                "enable_toc_enhance": True,
                "toc_top_n": 3,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="protocol benchmark",
        run_id="run-toc",
        task_id="T_TOC",
        event_id="EV_TOC",
        limit=5,
    )
    trace = store.export_rag_trace("run-toc")
    selected_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert [match.chunk.chunk_id for match in matches][:2] == [
        "CHUNK_INTRO",
        "CHUNK_BENCHMARK",
    ]
    assert selected_trace["toc_enhance"]["applied"] is True
    assert "CHUNK_BENCHMARK" in selected_trace["toc_enhance"]["added_chunk_ids"]


def test_hybrid_retriever_parent_expansion_replaces_child_chunks(tmp_path):
    parent_chunk = _chunk(
        "CHUNK_PARENT",
        "DOC_PARENT",
        "Section overview without the exact query phrase.",
        section_title="Results",
        metadata={"chunk_level": "parent", "child_chunk_ids": ["CHUNK_CHILD"]},
    )
    child_chunk = _chunk(
        "CHUNK_CHILD",
        "DOC_PARENT",
        "Claim support metrics improve traceability for this benchmark evidence.",
        section_title="Results",
        metadata={"chunk_level": "child", "parent_chunk_id": "CHUNK_PARENT"},
    )
    document = _document("DOC_PARENT")
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(document)
    store.write_chunks([parent_chunk, child_chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "retrieval_ranking_profile": RetrievalRankingProfile.FTS_ONLY.value,
                "enable_parent_expansion": True,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="claim support metrics traceability",
        run_id="run-parent",
        task_id="T_PARENT",
        event_id="EV_PARENT",
        limit=5,
    )
    trace = store.export_rag_trace("run-parent")
    selected_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_PARENT"]
    assert matches[0].expanded_from_child_count == 1
    assert matches[0].expanded_from_child_ids == ["CHUNK_CHILD"]
    assert selected_trace["parent_expansion"]["applied"] is True
    assert selected_trace["parent_expansion"]["replaced_child_chunk_ids"] == [
        "CHUNK_CHILD"
    ]


def test_hybrid_retriever_section_context_expansion_adds_same_section_chunk(tmp_path):
    matched_chunk = _chunk(
        "CHUNK_MATCHED",
        "DOC_SECTION",
        "The protocol benchmark reports recall improvement.",
        section_title="Evaluation",
        metadata={"section_path": ["Evaluation"]},
    )
    sibling_chunk = _chunk(
        "CHUNK_SIBLING",
        "DOC_SECTION",
        "The same evaluation section explains latency and ablation details.",
        section_title="Evaluation",
        metadata={"section_path": ["Evaluation"]},
    )
    other_chunk = _chunk(
        "CHUNK_OTHER",
        "DOC_SECTION",
        "Deployment notes are outside the evaluation section.",
        section_title="Deployment",
        metadata={"section_path": ["Deployment"]},
    )
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(_document("DOC_SECTION"))
    store.write_chunks([matched_chunk, sibling_chunk, other_chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "retrieval_ranking_profile": RetrievalRankingProfile.FTS_ONLY.value,
                "enable_section_context_expansion": True,
                "section_context_top_n": 1,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="protocol benchmark recall",
        run_id="run-section",
        task_id="T_SECTION",
        event_id="EV_SECTION",
        limit=5,
    )
    trace = store.export_rag_trace("run-section")
    selected_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert "CHUNK_MATCHED" in [match.chunk.chunk_id for match in matches]
    assert "CHUNK_SIBLING" in [match.chunk.chunk_id for match in matches]
    assert "CHUNK_OTHER" not in [match.chunk.chunk_id for match in matches]
    assert selected_trace["section_context_expansion"]["applied"] is True
    assert selected_trace["section_context_expansion"]["added_chunk_ids"] == [
        "CHUNK_SIBLING"
    ]


def test_hybrid_retriever_table_visual_intent_boost_prioritizes_structured_chunks(tmp_path):
    plain_chunk = _chunk(
        "CHUNK_PLAIN",
        "DOC_INTENT",
        "The report contains comparison metrics for the benchmark.",
        section_title="Metrics",
        metadata={"section_path": ["Metrics"]},
    )
    table_chunk = _chunk(
        "CHUNK_TABLE",
        "DOC_INTENT",
        "The report contains comparison metrics for the benchmark.",
        section_title="Metrics",
        metadata={
            "section_path": ["Metrics"],
            "table_count": 1,
            "table_columns": [["Model", "Accuracy"]],
            "table_rows": [[["AgentX", "0.91"]]],
        },
    )
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(_document("DOC_INTENT"))
    store.write_chunks([plain_chunk, table_chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "retrieval_ranking_profile": RetrievalRankingProfile.FTS_ONLY.value,
                "enable_table_visual_intent_boost": True,
                "table_visual_intent_boost_weight": 0.2,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="compare the benchmark table metrics",
        run_id="run-intent",
        task_id="T_INTENT",
        event_id="EV_INTENT",
        limit=2,
    )
    trace = store.export_rag_trace("run-intent")
    selected_chunks = trace["retrieval_events"][0]["metadata"]["retrieval_trace"][
        "selected_chunks"
    ]

    assert matches[0].chunk.chunk_id == "CHUNK_TABLE"
    assert matches[0].intent_boost_score > 0
    table_trace = next(item for item in selected_chunks if item["chunk_id"] == "CHUNK_TABLE")
    assert table_trace["table_visual_intent_boost"] > 0
