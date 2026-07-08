from open_deep_research.retrieval import RetrievalContextBuilder


def test_build_empty_context():
    builder = RetrievalContextBuilder()

    ctx = builder.build("test query", [])

    assert ctx.query == "test query"
    assert ctx.prompt_context == ""
    assert ctx.has_results is False
    assert ctx.chunk_count == 0


def test_build_context_formats_prompt_tree():
    builder = RetrievalContextBuilder(max_tokens=4000)
    results = [
        {
            "chunk_id": "abc123",
            "content": "This is the chunk content.",
            "document_id": "doc_1",
            "document_name": "document.pdf",
            "similarity": 0.85,
            "page_num": 5,
            "url": "https://example.com/doc.pdf",
            "section_path": ["Intro", "Results"],
        }
    ]

    ctx = builder.build("query", results)

    assert "ID: abc123" in ctx.prompt_context
    assert "document.pdf" in ctx.prompt_context
    assert "Page: 5" in ctx.prompt_context
    assert "Section: Intro > Results" in ctx.prompt_context
    assert "This is the chunk content." in ctx.prompt_context
    assert ctx.chunk_count == 1
    assert ctx.doc_aggs[0].document_id == "doc_1"


def test_normalize_is_backward_compatible():
    builder = RetrievalContextBuilder()

    old = builder._normalize(
        [{"id": "1", "content_with_weight": "text", "doc_id": "d1"}]
    )
    new = builder._normalize(
        [{"chunk_id": "2", "content": "text", "document_id": "d2"}]
    )

    assert old[0].chunk_id == "1"
    assert old[0].document_id == "d1"
    assert new[0].chunk_id == "2"
    assert new[0].document_id == "d2"


def test_build_from_chunk_retrieval_matches():
    class Chunk:
        chunk_id = "CHUNK_MATCH"
        text = "Retrieved match content."
        document_id = "DOC_MATCH"
        page_num = 4
        metadata = {"section_path": ["Intro", "Results"], "positions": [[4, 1, 2, 3, 4]]}

    class Document:
        title = "match.pdf"
        canonical_url = "https://example.com/match.pdf"
        original_url = "https://example.com/match.pdf"

    class Match:
        chunk = Chunk()
        document = Document()
        final_score = 0.91
        embedding_score = 0.66
        bm25_score = 0.72

    builder = RetrievalContextBuilder(max_tokens=4000, include_scores_in_context=True)

    ctx = builder.build("match query", [Match()], retrieval_params={"top_k": 5})

    assert ctx.has_results is True
    assert ctx.references[0].chunk_id == "CHUNK_MATCH"
    assert ctx.references[0].document_name == "match.pdf"
    assert ctx.references[0].section_path == ["Intro", "Results"]
    assert "Score Details:" in ctx.prompt_context
    assert ctx.scores[0].vector_score == 0.66
    assert ctx.to_trace_dict()["params"]["top_k"] == 5


def test_normalize_accepts_legacy_evidence_rows():
    builder = RetrievalContextBuilder()

    ctx = builder.build(
        "evidence query",
        [
            {
                "id": 7,
                "title": "legacy-source",
                "source_url": "https://example.com/legacy",
                "chunk_text": "Legacy evidence row content.",
                "relevance_score": 0.77,
                "metadata": {
                    "chunk_id": "DOC_X_C0001",
                    "document_id": "DOC_X",
                    "page": 9,
                    "section_path": ["Findings"],
                },
            }
        ],
    )

    assert ctx.references[0].chunk_id == "DOC_X_C0001"
    assert ctx.references[0].document_id == "DOC_X"
    assert ctx.references[0].page_num == 9
    assert ctx.references[0].section_path == ["Findings"]


def test_prompt_context_renders_structured_table_and_visual_metadata():
    builder = RetrievalContextBuilder(max_tokens=4000)

    ctx = builder.build(
        "compare table and chart metrics",
        [
            {
                "chunk_id": "CHUNK_STRUCTURED",
                "content": "The extracted table and chart describe revenue metrics.",
                "document_id": "DOC_STRUCTURED",
                "document_name": "report.pdf",
                "metadata": {
                    "table_count": 1,
                    "table_columns": [["Year", "Revenue"]],
                    "table_rows": [[["2024", "42"]]],
                    "has_visual": True,
                    "visual_kinds": ["bar_chart"],
                    "visual_data_points": ["2024 revenue=42"],
                    "caption_texts": ["Revenue by year"],
                },
            }
        ],
    )

    assert "Structured Evidence:" in ctx.prompt_context
    assert "Columns: Year; Revenue" in ctx.prompt_context
    assert "Row 1: 2024 | 42" in ctx.prompt_context
    assert "Data points: 2024 revenue=42" in ctx.prompt_context
    assert "Revenue by year" in ctx.prompt_context
