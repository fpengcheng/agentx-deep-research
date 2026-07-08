import json

import fitz
import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.dag import ResearchTask
from open_deep_research.deep_researcher import (
    _build_document_ingestion_pipeline,
    _persist_fulltext_evidence,
    _run_single_retrieval,
)
from open_deep_research.evidence import EvidenceStore
from open_deep_research.evidence.schema import SearchResult
from open_deep_research.ingestion import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    BlockType,
    DocumentBlock,
    DocumentFetcher,
    DocumentIngestionPipeline,
    FetchResult,
    HTMLParser,
    IngestionResult,
    PDFParserRouter,
    canonicalize_url,
    inspect_pdf,
)
from open_deep_research.ingestion.chunker import ChunkConfig, TextChunker
from open_deep_research.ingestion.pdf_parser import PDFParser
from open_deep_research.retrieval import HybridChunkRetriever
from open_deep_research.retrieval.providers.base import SearchResultCandidate


def test_canonicalize_url_removes_tracking_and_fragment():
    assert (
        canonicalize_url("HTTPS://Example.COM/report/?utm_source=x&keep=1#section")
        == "https://example.com/report?keep=1"
    )
    assert canonicalize_url("example.com/a?fbclid=abc") == "https://example.com/a"


def test_fetcher_rejects_oversized_document_without_raw_write(tmp_path, monkeypatch):
    class FakeResponse:
        url = "https://example.com/large"
        status_code = 200
        headers = {"content-type": "text/plain"}
        content = b"0123456789"
        encoding = "utf-8"

    monkeypatch.setattr(
        "open_deep_research.ingestion.fetcher.requests.get",
        lambda *args, **kwargs: FakeResponse(),
    )
    fetcher = DocumentFetcher(
        artifact_dir=tmp_path / "artifacts",
        max_content_size_bytes=5,
    )

    result = fetcher.fetch("https://example.com/large")

    assert result.error == "oversized_document:10>5"
    assert result.oversized_document is True
    assert result.raw_size_bytes == 10
    assert result.max_size_bytes == 5
    assert result.raw_bytes_path is None
    assert list((tmp_path / "artifacts" / "raw").iterdir()) == []


def test_pipeline_records_fetch_failure_trace_without_raising(tmp_path):
    class FailingFetcher:
        def fetch(self, url: str) -> FetchResult:
            return FetchResult(
                url=url,
                final_url=None,
                status_code=None,
                content_type="text/html",
                raw_bytes_path=None,
                raw_text=None,
                fetched_at="2026-06-09T00:00:00+00:00",
                error="timeout",
                fetch_time_ms=25,
                timeout=True,
                retry_count=2,
            )

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        fetcher=FailingFetcher(),
    )
    candidate = SearchResultCandidate(
        title="Timeout",
        url="https://example.com/timeout",
        provider="unit",
    )

    result = pipeline.ingest_candidate(candidate, store=store)

    assert result.error == "timeout"
    ingestion_trace = json.loads(
        (tmp_path / "ingestion_trace.json").read_text(encoding="utf-8")
    )
    assert ingestion_trace[0]["status"] == "failed"
    assert ingestion_trace[0]["fetch_trace"]["failure_reason"] == "timeout"
    assert ingestion_trace[0]["fetch_trace"]["timeout"] is True
    assert ingestion_trace[0]["fetch_trace"]["retry_count"] == 2


def test_fulltext_pipeline_builder_wires_fetcher_budget_controls(tmp_path):
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "evidence_store_path": str(tmp_path / "evidence.db"),
                "provider_timeout_seconds": 7,
                "provider_retry_attempts": 3,
                "pdf_max_bytes": 12345,
            }
        }
    )

    pipeline = _build_document_ingestion_pipeline(configurable)

    assert pipeline.fetcher.timeout_seconds == 7.0
    assert pipeline.fetcher.max_content_size_bytes == 12345
    assert pipeline.fetcher.max_retries == 2


def test_fulltext_retrieval_event_records_structured_ingestion_failures(
    tmp_path,
    monkeypatch,
):
    class FailingPipeline:
        def ingest_candidate(self, candidate, *, store, source_family=None):
            return IngestionResult(
                document=None,
                chunks=[],
                error="oversized_document:10>5",
                metadata={
                    "fetch_trace": {
                        "url": candidate.url,
                        "failure_reason": "oversized_document:10>5",
                        "oversized_document": True,
                        "raw_size_bytes": 10,
                        "max_size_bytes": 5,
                        "retry_count": 0,
                    }
                },
            )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher._build_document_ingestion_pipeline",
        lambda configurable: FailingPipeline(),
    )
    config = {
        "configurable": {
            "thread_id": "run-fulltext-failure",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 1,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FULLTEXT_FAIL",
        title="Failing fulltext",
        task_type="research",
        objective="Verify failure trace.",
        query="failure trace",
    )

    written = _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(
                title="Too Large",
                url="https://example.com/large",
                snippet="large",
                provider="unit",
                score=0.4,
            )
        ],
        retrieval_status="partial",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    trace = store.export_rag_trace("run-fulltext-failure")
    event = trace["retrieval_events"][0]
    query_constraint_trace = event["metadata"]["query_constraint_trace"]
    assert written == 0
    assert event["failure_reason"] == "https://example.com/large: oversized_document:10>5"
    assert query_constraint_trace["query"] == task.query
    assert query_constraint_trace["selected_providers"] == ["unit", "fulltext_ingestion"]
    assert query_constraint_trace["source_policy"] is None
    assert query_constraint_trace["provider_routing"]["fulltext_provider"] == "fulltext_ingestion"
    assert event["metadata"]["fetch_failure_count"] == 1
    assert event["metadata"]["ingestion_failures"][0]["error"] == "oversized_document:10>5"
    assert event["metadata"]["ingestion_failures"][0]["fetch_trace"][
        "oversized_document"
    ] is True


def test_pipeline_ingests_raw_html_and_reuses_cached_document(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        chunker=TextChunker(ChunkConfig(target_tokens=70, overlap_tokens=8, min_tokens=20)),
    )
    body = "\n\n".join(
        f"<p>Paragraph {index} states that AgentX needs document-backed chunks, "
        "source metadata, and claim-level support so downstream writers can cite "
        "specific evidence rather than relying on search snippets alone.</p>"
        for index in range(12)
    )
    candidate = SearchResultCandidate(
        title="AgentX Evidence Plan",
        url="https://example.com/report?utm_campaign=test#top",
        snippet="A plan for full-text evidence.",
        provider="unit",
        source_family_hint="official_doc",
        raw_content=f"""
        <html>
          <head><title>Ignored Candidate Title</title></head>
          <body>
            <nav>Navigation should be removed</nav>
            <h1>AgentX RAG Evidence Plan</h1>
            {body}
            <script>console.log("drop me")</script>
          </body>
        </html>
        """,
        metadata={"content_type": "text/html"},
    )

    result = pipeline.ingest_candidate(candidate, store=store)

    assert result.error is None
    assert result.document is not None
    assert result.document.canonical_url == "https://example.com/report"
    assert result.document.source_family == "official_doc"
    assert result.document.metadata["candidate_provider"] == "unit"
    assert result.document.metadata["fetch_trace"]["content_type"] == "text/html"
    assert result.document.metadata["fetch_trace"]["raw_size_bytes"] > 0
    assert result.document.metadata["fetch_trace"]["cache_hit"] is False
    assert len(result.chunks) > 1
    assert all("Navigation should be removed" not in chunk.text for chunk in result.chunks)
    assert all(chunk.document_id == result.document.document_id for chunk in result.chunks)
    assert store.get_document(result.document.document_id) == result.document
    assert store.get_chunks_by_document(result.document.document_id) == result.chunks
    ingestion_trace_path = tmp_path / "ingestion_trace.json"
    chunk_quality_trace_path = tmp_path / "chunk_quality_trace.json"
    ingestion_trace = json.loads(ingestion_trace_path.read_text(encoding="utf-8"))
    chunk_quality_trace = json.loads(
        chunk_quality_trace_path.read_text(encoding="utf-8")
    )
    assert ingestion_trace[0]["status"] == "success"
    assert ingestion_trace[0]["document_id"] == result.document.document_id
    assert ingestion_trace[0]["chunk_count"] == len(result.chunks)
    assert ingestion_trace[0]["fetch_trace"]["content_type"] == "text/html"
    assert ingestion_trace[0]["raw_size_bytes"] > 0
    assert chunk_quality_trace
    assert chunk_quality_trace[0]["chunk_id"] == result.chunks[0].chunk_id
    assert chunk_quality_trace[0]["token_count"] == result.chunks[0].token_count

    cached_result = pipeline.ingest_candidate(candidate, store=store)

    assert cached_result.used_cached_document is True
    assert cached_result.document == result.document
    assert cached_result.chunks == result.chunks
    ingestion_trace = json.loads(ingestion_trace_path.read_text(encoding="utf-8"))
    assert ingestion_trace[-1]["used_cached_document"] is True
    assert ingestion_trace[-1]["cache_hit"] is True
    assert ingestion_trace[-1]["fetch_trace"]["cache_hit"] is True


def test_html_parser_outputs_structured_blocks_and_preserves_tables():
    parsed = HTMLParser().parse(
        """
        <html>
          <body>
            <header>Site navigation should be removed</header>
            <h1>RAG Evaluation</h1>
            <p>Structured blocks preserve section-aware evidence.</p>
            <table>
              <thead><tr><th>Metric</th><th>Value</th></tr></thead>
              <tbody><tr><td>Recall@10</td><td>0.78</td></tr></tbody>
            </table>
            <footer>Copyright boilerplate should be removed</footer>
          </body>
        </html>
        """
    )

    block_types = [block.block_type for block in parsed.blocks]
    assert BlockType.HEADING in block_types
    assert BlockType.PARAGRAPH in block_types
    assert BlockType.TABLE in block_types
    assert "Site navigation should be removed" not in parsed.clean_text
    assert "Copyright boilerplate should be removed" not in parsed.clean_text
    assert "Recall@10" in parsed.clean_text
    assert parsed.parse_quality is not None
    assert parsed.parse_quality.table_block_count == 1
    assert parsed.metadata["parse_quality"]["table_block_count"] == 1


def test_pipeline_carries_document_block_metadata_into_chunks(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        chunker=TextChunker(ChunkConfig(target_tokens=120, overlap_tokens=0, min_tokens=10)),
    )
    candidate = SearchResultCandidate(
        title="Structured RAG Evidence",
        url="https://example.com/structured-rag",
        snippet="Structured parser output.",
        provider="unit",
        source_family_hint="official_doc",
        raw_content="""
        <html>
          <body>
            <h1>Evidence Trace</h1>
            <p>DocumentBlock metadata should flow into evidence chunks.</p>
            <table>
              <tr><th>Stage</th><th>Status</th></tr>
              <tr><td>Chunking</td><td>Preserved</td></tr>
            </table>
          </body>
        </html>
        """,
        metadata={"content_type": "text/html"},
    )

    result = pipeline.ingest_candidate(candidate, store=store)

    assert result.error is None
    assert result.document is not None
    assert result.document.metadata["parse_quality"]["table_block_count"] == 1
    assert result.chunks
    assert any(chunk.metadata.get("block_ids") for chunk in result.chunks)
    assert any(chunk.metadata.get("table_count", 0) >= 1 for chunk in result.chunks)
    assert any(chunk.metadata.get("section_path") == ["Evidence Trace"] for chunk in result.chunks)


def test_pipeline_ingests_plain_text_with_unknown_source_family(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        chunker=TextChunker(ChunkConfig(target_tokens=45, overlap_tokens=5, min_tokens=10)),
    )
    text = "\n\n".join(
        [
            "Executive summary: the current RAG path stores snippets and compressed evidence.",
            "Gap: full-text chunks, persistent embeddings, and claim-to-chunk support are still needed.",
            "Recommendation: ingest documents first, then score and select chunks for each task.",
        ]
        * 4
    )
    candidate = SearchResultCandidate(
        url="https://notes.local/rag.txt",
        provider="unit",
        raw_content=text,
        source_family_hint="unsupported-family",
        metadata={"content_type": "text/plain"},
    )

    result = pipeline.ingest_candidate(candidate, store=store)

    assert result.error is None
    assert result.document is not None
    assert result.document.source_family == "unknown"
    assert result.document.content_type == "text/plain"
    assert result.document.clean_text_path is not None
    assert len(result.chunks) >= 1
    assert "persistent embeddings" in result.chunks[0].text


def test_pdf_parser_and_chunker_preserve_page_numbers(tmp_path):
    pdf_path = tmp_path / "evidence.pdf"
    document = fitz.open()
    for page_number in range(1, 3):
        page = document.new_page()
        page.insert_text(
            (72, 72),
            f"Page {page_number} evidence paragraph about document-backed RAG chunks.",
        )
    document.save(pdf_path)
    document.close()

    parsed = PDFParser().parse_file(pdf_path)
    chunks = TextChunker(
        ChunkConfig(target_tokens=20, overlap_tokens=0, min_tokens=5),
    ).chunk_blocks(document_id="DOC_PDF", blocks=parsed.blocks)

    assert parsed.metadata["pages"] == 2
    assert {chunk.page_num for chunk in chunks} == {1, 2}


def test_pdf_parser_router_detects_layout_signals_and_marks_headers(tmp_path):
    pdf_path = tmp_path / "two-column-paper.pdf"
    document = fitz.open()
    for page_number in range(1, 4):
        page = document.new_page(width=600, height=800)
        page.insert_text((72, 24), "Running Header")
        page.insert_text((72, 72), "Abstract" if page_number == 1 else "Introduction")
        page.insert_text(
            (72, 110),
            "Methods results and DOI signals indicate a scientific paper. " * 4,
        )
        page.insert_text(
            (330, 110),
            "References and journal evidence appear in the right column. " * 4,
        )
        page.insert_text((72, 760), f"Page {page_number}")
    document.save(pdf_path)
    document.close()

    inspection = inspect_pdf(pdf_path)
    parsed = PDFParserRouter().parse_file(pdf_path)

    assert inspection.likely_two_column is True
    assert inspection.likely_scientific_paper is True
    assert parsed.metadata["pdf_parse_trace"]["selected_parser"] == "pymupdf_blocks"
    assert "likely_two_column_reading_order_risk" in parsed.metadata["pdf_parse_trace"]["warnings"]
    assert any(block.page_num == 1 for block in parsed.blocks)
    assert any(block.block_type == BlockType.HEADER_FOOTER for block in parsed.blocks)
    assert all("Running Header" not in chunk for chunk in parsed.clean_text.split("\n\n"))


def test_pdf_inspection_flags_scanned_or_empty_pdf(tmp_path):
    pdf_path = tmp_path / "scanned.pdf"
    document = fitz.open()
    document.new_page(width=400, height=400)
    document.new_page(width=400, height=400)
    document.save(pdf_path)
    document.close()

    inspection = inspect_pdf(pdf_path)

    assert inspection.empty_page_ratio == 1.0
    assert inspection.likely_scanned is True


def test_adaptive_chunker_adds_parent_child_and_sentence_window_metadata():
    blocks = [
        DocumentBlock(
            block_id="B1",
            block_type=BlockType.HEADING,
            text="# Results",
            section_path=["Results"],
        ),
        DocumentBlock(
            block_id="B2",
            block_type=BlockType.PARAGRAPH,
            text=(
                "First sentence supports the result. Second sentence adds context. "
                "Third sentence gives measurable details."
            ),
            section_path=["Results"],
        ),
        DocumentBlock(
            block_id="B3",
            block_type=BlockType.TABLE,
            text="| Metric | Value |\n|---|---|\n| Recall@10 | 0.78 |",
            section_path=["Results"],
        ),
        DocumentBlock(
            block_id="B4",
            block_type=BlockType.PARAGRAPH,
            text=(
                "Fourth sentence explains the table. Fifth sentence describes limitations. "
                "Sixth sentence points to verification."
            ),
            section_path=["Results"],
        ),
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=22,
            child_min_tokens=8,
            child_max_tokens=40,
            enable_parent_child_chunks=True,
            enable_sentence_window_metadata=True,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_ADAPT", blocks=blocks)
    parents = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "parent"]
    children = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "child"]

    assert parents
    assert children
    assert all(child.metadata.get("parent_chunk_id") for child in children)
    assert any(child.metadata.get("table_count", 0) >= 1 for child in children)
    assert any(
        child.metadata.get("prev_chunk_id") or child.metadata.get("next_chunk_id")
        for child in children
    )
    assert all(child.metadata["quality"]["size_compliance"] > 0 for child in children)


@pytest.mark.asyncio
async def test_single_retrieval_persists_fulltext_chunks_when_enabled(tmp_path):
    config = {
        "configurable": {
            "thread_id": "run-fulltext",
            "search_provider_chain": ["local_mock"],
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "enable_fulltext_ingestion": True,
            "enable_chunk_level_evidence": True,
            "max_documents_to_fetch_per_task": 2,
            "max_chunks_for_task_writer": 4,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FULLTEXT",
        title="Compare A2A and MCP",
        task_type="research",
        objective="Find official evidence about protocol differences.",
        query="Google recently released A2A protocol and MCP protocol comparison",
        coverage_ids=["C1"],
        preferred_source_families=["web"],
    )

    retrieval, _, _ = await _run_single_retrieval(
        task=task,
        query=task.query,
        configurable=configurable,
        config=config,
        store=store,
        provider_name="local_mock",
        task_source_text=task.objective,
        round_number=1,
    )

    evidence_rows = store.search_by_task(task.task_id)
    trace = store.export_rag_trace("run-fulltext")

    assert retrieval.retrieval_status in {"success", "partial"}
    assert evidence_rows
    assert all(row["metadata"]["fulltext_ingestion"] for row in evidence_rows)
    assert all(row["metadata"]["chunk_id"] for row in evidence_rows)
    assert trace["counts"]["documents"] >= 1
    assert trace["counts"]["chunks"] >= 1
    assert trace["counts"]["retrieval_events"] == 1
    query_constraint_trace = trace["retrieval_events"][0]["metadata"][
        "query_constraint_trace"
    ]
    assert query_constraint_trace["query"] == task.query
    assert "fulltext_ingestion" in query_constraint_trace["selected_providers"]
    assert query_constraint_trace["constraints"]["source_constraint"] == "none"
    assert query_constraint_trace["constraints"]["requires_official_source"] is True
    assert query_constraint_trace["constraints"]["requires_recent"] is True
    assert query_constraint_trace["source_policy"] == "official"
    assert query_constraint_trace["source_family_requested"] == ["official_doc"]
    assert query_constraint_trace["source_family_allowed"] == [
        "official_doc",
        "company_doc",
    ]
    assert query_constraint_trace["provider_routing"]["fulltext_provider"] == "fulltext_ingestion"
    assert query_constraint_trace["provider_routing"]["attempted_providers"] == [
        "local_mock"
    ]
    assert query_constraint_trace["provider_routing"]["provider_attempts"][0][
        "status"
    ] in {"success", "partial"}
    assert query_constraint_trace["provider_routing"]["fallback_used"] is False


def test_hybrid_chunk_retriever_searches_chunks_and_writes_scores(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        chunker=TextChunker(ChunkConfig(target_tokens=60, overlap_tokens=4, min_tokens=10)),
    )
    candidate = SearchResultCandidate(
        title="Chunk Retrieval Note",
        url="https://example.com/chunk-retrieval",
        provider="unit",
        source_family_hint="web",
        raw_content="\n\n".join(
            [
                "Hybrid retrieval should combine full-text keyword matching with embedding similarity.",
                "Claim support should bind generated claims to exact chunk identifiers.",
                "A citation renderer can map chunk identifiers back to document metadata.",
            ]
            * 3
        ),
        metadata={"content_type": "text/plain"},
    )
    pipeline.ingest_candidate(candidate, store=store)
    documents = store.list_documents()
    assert documents
    assert documents[0].citation_safe is True
    assert documents[0].source_quality_tier == "medium"
    assert documents[0].classification_confidence == 0.7
    assert documents[0].metadata["citation_safe"] is True
    assert documents[0].metadata["source_quality_tier"] == "medium"
    config = Configuration.from_runnable_config(
        {
            "configurable": {
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": "auto",
                "evidence_store_path": str(tmp_path / "evidence.db"),
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
            }
        }
    )
    retriever = HybridChunkRetriever(store=store, configurable=config)

    matches = retriever.retrieve(
        query="claim support exact chunk identifiers",
        run_id="run-chunks",
        task_id="T_CHUNKS",
        limit=2,
    )

    assert matches
    assert matches[0].rank == 1
    assert matches[0].final_score > 0
    assert matches[0].support_potential_score > 0
    assert matches[0].source_quality_score > 0
    assert matches[0].freshness_score > 0
    assert "chunk identifiers" in matches[0].chunk.text
    assert store.get_top_chunks_for_task("run-chunks", "T_CHUNKS", limit=2)
    trace = store.export_rag_trace("run-chunks")
    assert trace["counts"]["chunk_scores"] >= 1
    embeddings = store.get_chunk_embeddings(
        [match.chunk.chunk_id for match in matches],
        "mock",
        "deterministic-mock-64",
    )
    assert set(embeddings) == {match.chunk.chunk_id for match in matches}
    assert all(len(vector) == 64 for vector in embeddings.values())
