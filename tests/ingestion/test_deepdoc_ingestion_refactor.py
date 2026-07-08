
from pathlib import Path

from open_deep_research.configuration import Configuration
from open_deep_research.deep_researcher import _build_document_ingestion_pipeline
from open_deep_research.evidence import EvidenceStore
from open_deep_research.ingestion.block_cleaner import BlockCleaningPipeline
from open_deep_research.ingestion.chunker import AdaptiveChunkConfig, AdaptiveEvidenceChunker
from open_deep_research.ingestion.deepdoc_adapter import DeepDocPDFParser
from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    Position,
    TableBlock,
)
from open_deep_research.ingestion.document_pipeline import DocumentIngestionPipeline
from open_deep_research.ingestion.docx_parser import DOCXParser
from open_deep_research.ingestion.html_parser import HTMLParser, ParsedDocument
from open_deep_research.ingestion.markdown_parser import MarkdownParser
from open_deep_research.ingestion.media_enhancer import MockMediaEnhancer
from open_deep_research.ingestion.pdf_position_metadata import extract_pdf_positions
from open_deep_research.ingestion.spreadsheet_parser import SpreadsheetParser
from open_deep_research.ingestion.title_resolver import TitleResolver
from open_deep_research.ingestion.unified_parser import UnifiedDocumentParser
from open_deep_research.retrieval.providers.base import SearchResultCandidate


def test_pdf_position_metadata_extracts_deepdoc_position_tag():
    positions = extract_pdf_positions(
        {"text": "@@2\t10.5\t200.5\t30\t90##Important evidence text"}
    )

    assert [position.to_list() for position in positions] == [[2, 10.5, 200.5, 30.0, 90.0]]


def test_parser_item_adapter_preserves_rich_table_and_image_metadata():
    table_block = DocumentBlock.from_parser_item(
        {
            "index": 1,
            "doc_type_kwd": "table",
            "text": "Revenue: 100",
            "html": "<table><tr><td>Revenue</td><td>100</td></tr></table>",
            "rows": [["Revenue", "100"]],
            "columns": ["Metric", "Value"],
            "source_sheet": "SheetA",
            "row_start": 2,
            "row_end": 2,
            "layout_type": "table",
            "layout_confidence": 0.91,
            "table_structure_confidence": 0.88,
        },
        document_id="DOC_rich",
        parser_name="deepdoc",
    )
    image_block = DocumentBlock.from_parser_item(
        {
            "index": 2,
            "doc_type_kwd": "figure",
            "text": "Chart image",
            "image_ref": "media://chart",
            "image_path": "/tmp/chart.png",
            "layout_type": "figure",
            "ocr_route": "deepdoc_layout",
        },
        document_id="DOC_rich",
        parser_name="deepdoc",
    )

    assert table_block.block_type == BlockType.TABLE
    assert table_block.table.html.startswith("<table>")
    assert table_block.table.source_sheet == "SheetA"
    assert table_block.to_chunk_metadata()["row_range"] == [2, 2]
    assert table_block.to_chunk_metadata()["parser.layout_confidence"] == 0.91
    assert image_block.block_type == BlockType.IMAGE
    assert image_block.to_chunk_metadata()["media.ref"] == "media://chart"
    assert image_block.to_chunk_metadata()["media.artifact_path"] == "/tmp/chart.png"
    assert image_block.to_chunk_metadata()["parser.ocr_route"] == "deepdoc_layout"


def test_deepdoc_adapter_normalizes_table_figure_images_and_trace(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")

    class FakeDeepDocParser:
        def parse_into_bboxes(self, path):
            assert str(path).endswith("sample.pdf")
            return [
                {
                    "page_number": 1,
                    "layout_type": "table",
                    "text": "<table><tr><td>Revenue</td><td>100</td></tr></table>",
                    "positions": [[1, 10, 120, 20, 80]],
                    "image": b"fake-table-image",
                },
                {
                    "page_number": 1,
                    "layout_type": "figure",
                    "text": "Revenue chart",
                    "positions": [[1, 130, 220, 20, 120]],
                    "image": b"fake-figure-image",
                },
            ]

    parsed = DeepDocPDFParser(parser_factory=FakeDeepDocParser).parse_file(pdf_path)

    assert parsed.metadata["pdf_parse_trace"]["table_count"] == 1
    assert parsed.metadata["pdf_parse_trace"]["image_count"] == 1
    table = next(block for block in parsed.blocks if block.block_type == BlockType.TABLE)
    image = next(block for block in parsed.blocks if block.block_type == BlockType.IMAGE)
    assert table.table.html.startswith("<table>")
    assert table.metadata["media.data_url"].startswith("data:image/png;base64,")
    assert table.positions[0].to_list() == [1, 10.0, 120.0, 20.0, 80.0]
    assert image.image_ref.startswith("deepdoc-media://")
    assert image.metadata["parser.image_extraction_route"] == "deepdoc_box_image"


def test_deepdoc_adapter_repairs_two_column_reading_order_with_narrow_fragments(tmp_path):
    pdf_path = tmp_path / "two-column.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")

    class FakeDeepDocParser:
        def parse_into_bboxes(self, path):
            assert str(path).endswith("two-column.pdf")
            return [
                {
                    "page_number": 1,
                    "layout_type": "title",
                    "text": "Left section heading",
                    "x0": 52,
                    "x1": 256,
                    "top": 570,
                    "bottom": 584,
                },
                {
                    "page_number": 1,
                    "layout_type": "text",
                    "text": "right column first line",
                    "x0": 314,
                    "x1": 560,
                    "top": 572,
                    "bottom": 584,
                    "col_id": 2,
                },
                {
                    "page_number": 1,
                    "layout_type": "text",
                    "text": "left column first line",
                    "x0": 52,
                    "x1": 300,
                    "top": 582,
                    "bottom": 598,
                    "col_id": 0,
                },
                {
                    "page_number": 1,
                    "layout_type": "text",
                    "text": "left narrow continuation",
                    "x0": 246,
                    "x1": 298,
                    "top": 609,
                    "bottom": 618,
                    "col_id": 1,
                },
                {
                    "page_number": 1,
                    "layout_type": "equation",
                    "text": "(11) r = sqrt(beta)",
                    "x0": 114,
                    "x1": 298,
                    "top": 630,
                    "bottom": 646,
                },
                {
                    "page_number": 1,
                    "layout_type": "text",
                    "text": "right column second line",
                    "x0": 313,
                    "x1": 558,
                    "top": 616,
                    "bottom": 628,
                    "col_id": 2,
                },
            ]

    parsed = DeepDocPDFParser(parser_factory=FakeDeepDocParser).parse_file(pdf_path)

    texts = [block.text for block in parsed.blocks]
    assert texts == [
        "Left section heading",
        "left column first line",
        "left narrow continuation",
        "(11) r = sqrt(beta)",
        "right column first line",
        "right column second line",
    ]
    assert parsed.metadata["pdf_parse_trace"]["reading_order"]["columnar_pages"] == 1
    assert parsed.blocks[2].metadata["parser.reading_column"] == 0


def test_deepdoc_adapter_reduces_zoom_for_oversized_pdf_pages(tmp_path, monkeypatch):
    import fitz

    pdf_path = tmp_path / "oversized.pdf"
    doc = fitz.open()
    doc.new_page(width=11112, height=7925)
    doc.save(pdf_path)
    doc.close()

    seen = {}

    class FakeDeepDocParser:
        def parse_into_bboxes(self, path, zoomin=3):
            seen["path"] = path
            seen["zoomin"] = zoomin
            return [
                {
                    "page_number": 1,
                    "layout_type": "text",
                    "text": "oversized page text",
                    "positions": [[1, 0, 100, 0, 50]],
                }
            ]

    monkeypatch.setenv("AGENTX_DEEPDOC_ZOOM", "3")
    monkeypatch.setenv("AGENTX_DEEPDOC_MAX_CV_DIMENSION", "32000")

    parsed = DeepDocPDFParser(parser_factory=FakeDeepDocParser).parse_file(pdf_path)

    assert seen["path"].endswith("oversized.pdf")
    assert seen["zoomin"] == 2
    assert parsed.metadata["pdf_parse_trace"]["zoomin"] == 2
    assert parsed.metadata["pdf_parse_trace"]["parser_attempts"][0]["zoomin"] == 2


def test_pipeline_materializes_table_media_payloads(tmp_path):
    pipeline = DocumentIngestionPipeline(artifact_dir=tmp_path)
    block = DocumentBlock(
        block_id="table_media",
        block_type=BlockType.TABLE,
        text="Metric Value\nRevenue 100",
        image_ref="deepdoc-media://table",
        metadata={
            "media.data_url": "data:image/png;base64,aGVsbG8=",
            "image_data_url": "data:image/png;base64,aGVsbG8=",
        },
    )

    [materialized] = pipeline._materialize_media_artifacts(
        blocks=[block],
        document_id="DOC_table",
    )

    artifact_path = materialized.metadata["media.artifact_path"]
    assert Path(artifact_path).exists()
    assert materialized.block_type == BlockType.TABLE
    assert materialized.metadata["image_path"] == artifact_path
    assert materialized.metadata["media.ref"] == "deepdoc-media://table"
    assert "media.data_url" not in materialized.metadata
    assert "image_data_url" not in materialized.metadata


def test_unified_parser_records_deepdoc_success_and_fallback_trace(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")

    class SuccessfulDeepDoc:
        def parse_file(self, path, *, content_type=None):
            return ParsedDocument(
                title="deepdoc",
                clean_text="deepdoc text",
                content_type=content_type,
                blocks=[
                    DocumentBlock(
                        block_id="b1",
                        block_type=BlockType.PARAGRAPH,
                        text="deepdoc text",
                    )
                ],
                metadata={"pdf_parse_trace": {"selected_parser": "agentx-deepdoc-v1"}},
            )

    parser = UnifiedDocumentParser(deepdoc_parser=SuccessfulDeepDoc())
    parsed = parser.parse_file(pdf_path, content_type="application/pdf")

    assert parsed.metadata["pdf_parse_trace"]["selected_parser"] == "agentx-deepdoc-v1"
    assert parsed.metadata["pdf_parse_trace"]["fallback_used"] is False

    class FailingDeepDoc:
        def parse_file(self, path, *, content_type=None):
            raise RuntimeError("missing local OCR model")

    class FallbackPDF:
        def parse_file(self, path, *, content_type=None):
            return ParsedDocument(
                title="fallback",
                clean_text="fallback text",
                content_type=content_type,
                metadata={
                    "pdf_parse_trace": {
                        "selected_parser": "pymupdf_blocks",
                        "parser_attempts": [{"parser": "pymupdf_blocks", "status": "success"}],
                    }
                },
            )

    parser = UnifiedDocumentParser(deepdoc_parser=FailingDeepDoc(), pdf_parser=FallbackPDF())
    parsed = parser.parse_file(pdf_path, content_type="application/pdf")
    trace = parsed.metadata["pdf_parse_trace"]

    assert trace["selected_parser"] == "pymupdf_blocks"
    assert trace["fallback_used"] is True
    assert trace["parser_attempts"][0]["parser"] == "deepdoc"
    assert trace["parser_attempts"][0]["status"] == "failed"

    class UnavailableDeepDoc:
        def availability_status(self):
            return {
                "available": False,
                "reason": "ModuleNotFoundError",
                "message": "No module named 'beartype'",
            }

        def parse_file(self, path, *, content_type=None):
            raise AssertionError("unavailable parser should not be called")

    parser = UnifiedDocumentParser(deepdoc_parser=UnavailableDeepDoc(), pdf_parser=FallbackPDF())
    parsed = parser.parse_file(pdf_path, content_type="application/pdf")
    trace = parsed.metadata["pdf_parse_trace"]

    assert trace["fallback_used"] is True
    assert trace["parser_attempts"][0]["status"] == "skipped"
    assert trace["parser_attempts"][0]["reason"] == "deepdoc_unavailable"
    assert trace["parser_attempts"][0]["availability"]["reason"] == "ModuleNotFoundError"


def test_block_cleaning_pipeline_removes_boilerplate_and_keeps_citation_heavy_text():
    blocks = [
        _block("h1", "Copyright Example Corp", metadata={"is_header_footer_candidate": True}),
        _block("h2", "Copyright Example Corp", metadata={"is_header_footer_candidate": True}),
        _block("h3", "Copyright Example Corp", metadata={"is_header_footer_candidate": True}),
        _block("doi", "Important measurement DOI 10.1234/example reported in 2024."),
    ]

    result = BlockCleaningPipeline().clean_blocks(blocks)

    assert [block.block_id for block in result.blocks] == ["doi"]
    assert result.blocks[0].text.startswith("Important measurement")
    trace = result.trace()
    assert trace["mode"] == "strong"
    assert trace["decision_count"] == 3
    assert {decision["reason"] for decision in trace["decisions"]} == {"header_footer"}

    conservative = BlockCleaningPipeline(mode="conservative").clean_blocks(blocks)
    assert conservative.trace()["mode"] == "conservative"
    assert {block.block_id for block in conservative.blocks} == {"h1", "h2", "h3", "doi"}


def test_adaptive_chunker_emits_media_child_with_context_positions_and_parent():
    blocks = [
        _block("intro", "The section introduces revenue, margin, and cash flow.", section_path=["Results"]),
        DocumentBlock(
            block_id="table",
            block_type=BlockType.TABLE,
            text="Metric: Revenue; Value: 100",
            section_path=["Results"],
            page_num=3,
            positions=[Position(page_num=3, x0=10, x1=200, top=40, bottom=120)],
            layout_type=LayoutType.TABLE,
            table=TableBlock(header_rows=[["Metric", "Value"]], rows=[["Revenue", "100"]]),
            metadata={"should_index": True, "should_cite": True},
        ),
        _block("tail", "The section then explains why revenue changed.", section_path=["Results"]),
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=20,
            child_min_tokens=1,
            child_max_tokens=80,
            enable_parent_child_chunks=True,
            enable_sentence_window_metadata=True,
            enable_media_context=True,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_media", blocks=blocks, metadata={})

    parents = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "parent"]
    children = [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "child"]
    media_children = [chunk for chunk in children if chunk.metadata.get("table_count") == 1]

    assert parents
    assert media_children
    media = media_children[0]
    assert media.metadata["block_ids"] == ["table"]
    assert "context_above" in media.metadata
    assert "context_below" in media.metadata
    assert media.metadata["positions"] == [[3, 10.0, 200.0, 40.0, 120.0]]
    assert media.metadata["page_range"] == [3, 3]
    assert media.metadata["parent_chunk_id"] in {parent.chunk_id for parent in parents}
    assert all(parent.metadata["should_cite"] is False for parent in parents)


def test_adaptive_chunker_does_not_merge_short_tail_into_table_chunk():
    blocks = [
        _block("intro", "Section intro.", section_path=["Section"]),
        DocumentBlock(
            block_id="table",
            block_type=BlockType.TABLE,
            text="Metric: Revenue; Value: 100",
            section_path=["Section"],
            table=TableBlock(header_rows=[["Metric", "Value"]], rows=[["Revenue", "100"]]),
            metadata={"should_index": True, "should_cite": True},
        ),
        _block("tail", "Short tail.", section_path=["Later"]),
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=20,
            child_min_tokens=20,
            child_max_tokens=80,
            enable_parent_child_chunks=False,
            enable_table_aware_chunking=True,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_table_tail", blocks=blocks, metadata={})
    table_chunks = [chunk for chunk in chunks if chunk.metadata.get("table_count") == 1]

    assert table_chunks
    assert table_chunks[0].metadata["block_types"] == ["table"]


def test_adaptive_chunker_splits_oversized_table_chunks():
    rows = [[f"row {index} metric revenue", f"value {index}"] for index in range(40)]
    table_text = "\n".join(" ".join(row) for row in rows)
    blocks = [
        DocumentBlock(
            block_id="large-table",
            block_type=BlockType.TABLE,
            text=table_text,
            section_path=["Large Table"],
            table=TableBlock(
                header_rows=[["Metric", "Value"]],
                columns=["Metric", "Value"],
                rows=rows,
            ),
            metadata={"should_index": True, "should_cite": True},
        )
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=30,
            child_min_tokens=1,
            child_max_tokens=60,
            enable_parent_child_chunks=False,
            enable_table_aware_chunking=True,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_large_table", blocks=blocks, metadata={})
    table_chunks = [chunk for chunk in chunks if chunk.metadata.get("table_count") == 1]

    assert len(table_chunks) > 1
    assert all(chunk.token_count <= 60 for chunk in table_chunks)
    assert {chunk.metadata.get("media_split_part_count") for chunk in table_chunks} == {len(table_chunks)}
    assert len({chunk.metadata.get("table_id") for chunk in table_chunks}) == 1
    assert [chunk.metadata.get("table_part_index") for chunk in table_chunks] == list(range(len(table_chunks)))
    assert {chunk.metadata.get("table_part_count") for chunk in table_chunks} == {len(table_chunks)}
    assert all(chunk.metadata.get("table_row_range") for chunk in table_chunks)
    assert all(chunk.metadata.get("table_full_row_count") == len(rows) for chunk in table_chunks)


def test_adaptive_chunker_enforces_child_max_chars_for_large_blocks():
    blocks = [
        _block(
            "large-html-section",
            " ".join(f"metric_{index}" for index in range(3000)),
            section_path=["Large Section"],
        )
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=2000,
            child_min_tokens=1,
            child_max_tokens=4000,
            child_max_chars=3000,
            enable_parent_child_chunks=False,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_large_section", blocks=blocks, metadata={})

    assert chunks
    assert max(len(chunk.text) for chunk in chunks) <= 3000


def test_title_resolver_builds_nested_sections_from_regex_frequency():
    blocks = [
        _block("h1", "1 Overview"),
        _block("p1", "Overview body."),
        _block("h2", "1.1 Scope"),
        _block("p2", "Scope body."),
        _block("h3", "1.1.1 Detail"),
        _block("p3", "Detail body."),
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=16,
            child_min_tokens=1,
            child_max_tokens=60,
            enable_parent_child_chunks=True,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_titles", blocks=blocks, metadata={})
    child_paths = [
        tuple(chunk.metadata.get("section_path") or [])
        for chunk in chunks
        if chunk.metadata.get("chunk_level") == "child"
    ]

    assert ("Overview",) in child_paths
    assert ("Overview", "Scope") in child_paths
    assert ("Overview", "Scope", "Detail") in child_paths


def test_title_resolver_uses_layout_fallback_without_regex():
    block = DocumentBlock(
        block_id="layout-title",
        block_type=BlockType.PARAGRAPH,
        text="Executive Summary",
        layout_type=LayoutType.TITLE,
    )
    resolved = TitleResolver().resolve([block])[block.block_id]

    assert resolved.is_title is True
    assert resolved.source in {"parser_block_type", "layout_fallback"}
    assert resolved.normalized_title == "Executive Summary"


def test_fulltext_profile_uses_strong_ingestion_defaults(tmp_path):
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "rag_profile": "dag_fulltext",
                "evidence_store_path": str(tmp_path / "evidence.db"),
            }
        }
    )

    pipeline = _build_document_ingestion_pipeline(configurable)

    assert configurable.enable_deepdoc_parser is True
    assert configurable.enable_block_cleaning is True
    assert configurable.block_cleaning_mode == "strong"
    assert configurable.enable_media_context is True
    assert configurable.enable_child_delimiter_split is True
    assert configurable.enable_position_propagation is True
    assert configurable.enable_parent_expansion is True
    assert isinstance(pipeline.chunker, AdaptiveEvidenceChunker)
    assert pipeline.chunker.config.enable_position_propagation is True
    assert pipeline.block_cleaner.mode == "strong"
    assert pipeline.enable_block_cleaning is True
    assert pipeline.unified_parser.enable_deepdoc_pdf is True


def test_pipeline_records_structured_parser_version_for_plain_text(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        chunker=AdaptiveEvidenceChunker(
            AdaptiveChunkConfig(
                child_target_tokens=20,
                child_min_tokens=1,
                child_max_tokens=80,
                enable_parent_child_chunks=True,
            )
        ),
    )
    candidate = SearchResultCandidate(
        title="Plain Text",
        url="https://workspace.local/assets/plain.txt",
        provider="unit",
        raw_content="Plain text evidence is parsed into document blocks.",
        metadata={"content_type": "text/plain"},
    )

    result = pipeline.ingest_candidate(candidate, store=store, source_family="local")

    assert result.error is None
    assert result.document is not None
    assert result.document.parser_version == UnifiedDocumentParser.parser_version
    assert {chunk.metadata.get("chunk_level") for chunk in result.chunks} == {"parent", "child"}


def test_adaptive_chunker_can_disable_position_propagation():
    blocks = [
        DocumentBlock(
            block_id="p1",
            block_type=BlockType.PARAGRAPH,
            text="Positioned paragraph with enough content to become evidence.",
            section_path=["Evidence"],
            page_num=2,
            positions=[Position(page_num=2, x0=10, x1=200, top=20, bottom=80)],
        )
    ]
    chunker = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(
            child_target_tokens=20,
            child_min_tokens=1,
            child_max_tokens=80,
            enable_parent_child_chunks=True,
            enable_position_propagation=False,
        )
    )

    chunks = chunker.chunk_blocks(document_id="DOC_no_pos", blocks=blocks, metadata={})

    assert chunks
    assert all("positions" not in chunk.metadata for chunk in chunks)
    assert all("page_range" not in chunk.metadata for chunk in chunks)


def test_pipeline_uses_mock_media_enhancement_without_external_api(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        enable_vlm_media_enhancement=True,
        media_enhancer=MockMediaEnhancer(descriptions={}),
    )
    candidate = SearchResultCandidate(
        title="Table Source",
        url="https://example.com/table",
        provider="unit",
        raw_content="""
        <html><body>
          <h1>Results</h1>
          <table><tr><th>Metric</th><th>Value</th></tr><tr><td>Revenue</td><td>100</td></tr></table>
        </body></html>
        """,
        metadata={"content_type": "text/html"},
    )

    result = pipeline.ingest_candidate(candidate, store=store, source_family="local")

    assert result.error is None
    assert result.document is not None
    trace = result.document.metadata["media_enhancement_trace"]
    assert trace["mocked"] is True
    assert trace["event_count"] == 1
    table_chunks = [chunk for chunk in result.chunks if chunk.metadata.get("table_count") == 1]
    assert table_chunks
    assert table_chunks[0].metadata["source_metadata"]["title"] == "Table Source"
    assert "Visual description: Mock table description." in table_chunks[0].text
    assert table_chunks[0].metadata["media_descriptions"] == ["Mock table description."]


def test_structured_file_parsers_emit_document_blocks(tmp_path):
    markdown = """
# Report

Intro paragraph.

```python
print("kept")
```

| Metric | Value |
| --- | --- |
| Revenue | 100 |
"""
    md_parsed = MarkdownParser().parse(markdown)
    assert any(block.block_type == BlockType.HEADING for block in md_parsed.blocks)
    assert any(block.block_type == BlockType.CODE for block in md_parsed.blocks)
    assert any(block.block_type == BlockType.TABLE for block in md_parsed.blocks)

    csv_path = tmp_path / "metrics.csv"
    csv_path.write_text("Metric,Value\nRevenue,100\nMargin,20\n", encoding="utf-8")
    sheet_parsed = SpreadsheetParser().parse_file(csv_path)
    assert sheet_parsed.blocks[0].block_type == BlockType.TABLE
    assert sheet_parsed.blocks[0].table.rows == [["Revenue", "100"], ["Margin", "20"]]

    import docx

    docx_path = tmp_path / "report.docx"
    document = docx.Document()
    document.add_heading("Report", level=1)
    document.add_paragraph("Body paragraph.")
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Metric"
    table.rows[0].cells[1].text = "Value"
    table.rows[1].cells[0].text = "Revenue"
    table.rows[1].cells[1].text = "100"
    document.save(docx_path)

    docx_parsed = DOCXParser().parse_file(str(docx_path))
    assert any(block.block_type == BlockType.HEADING for block in docx_parsed.blocks)
    assert any(block.block_type == BlockType.TABLE for block in docx_parsed.blocks)


def test_docx_parser_extracts_images_and_dynamic_table_headers(tmp_path):
    import docx

    png_path = tmp_path / "pixel.png"
    png_path.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
        b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    docx_path = tmp_path / "rich.docx"
    document = docx.Document()
    document.add_heading("Financials", level=1)
    document.add_paragraph("The image below is part of the evidence.")
    document.add_picture(str(png_path))
    table = document.add_table(rows=4, cols=3)
    table.rows[0].cells[0].text = "Year"
    table.rows[0].cells[1].text = "Revenue"
    table.rows[0].cells[2].text = "Margin"
    table.rows[1].cells[0].text = "Calendar"
    table.rows[1].cells[1].text = "USD"
    table.rows[1].cells[2].text = "Percent"
    table.rows[2].cells[0].text = "2024"
    table.rows[2].cells[1].text = "100"
    table.rows[2].cells[2].text = "20"
    table.rows[3].cells[0].text = "2025"
    table.rows[3].cells[1].text = "120"
    table.rows[3].cells[2].text = "25"
    document.save(docx_path)

    parsed = DOCXParser().parse_file(str(docx_path))

    images = [block for block in parsed.blocks if block.block_type == BlockType.IMAGE]
    tables = [block for block in parsed.blocks if block.block_type == BlockType.TABLE]

    assert images
    assert images[0].metadata["media.data_url"].startswith("data:image/")
    assert images[0].metadata["parser.image_extraction_route"] == "docx_relationship_part"
    assert tables
    assert len(tables[0].table.header_rows) == 2
    assert tables[0].metadata["docx.table_header_strategy"] == "dynamic_non_numeric_rows"


def test_docx_parser_preserves_body_order_for_table_section_paths(tmp_path):
    import docx

    docx_path = tmp_path / "ordered.docx"
    document = docx.Document()
    document.add_heading("First Section", level=1)
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Metric"
    table.rows[0].cells[1].text = "Value"
    table.rows[1].cells[0].text = "Revenue"
    table.rows[1].cells[1].text = "100"
    document.add_heading("Second Section", level=1)
    document.add_paragraph("Later paragraph.")
    document.save(docx_path)

    parsed = DOCXParser().parse_file(str(docx_path))
    table_block = next(block for block in parsed.blocks if block.block_type == BlockType.TABLE)
    second_heading = next(block for block in parsed.blocks if block.text == "Second Section")

    assert parsed.blocks.index(table_block) < parsed.blocks.index(second_heading)
    assert table_block.section_path == ["First Section"]
    assert table_block.table.caption == "First Section"


def test_spreadsheet_parser_splits_large_tables_and_preserves_ranges(tmp_path):
    csv_path = tmp_path / "metrics.csv"
    csv_path.write_text("Metric,Value\nRevenue,100\nMargin,20\nCash,30\n", encoding="utf-8")

    parsed = SpreadsheetParser(chunk_rows=1).parse_file(csv_path)
    table_blocks = [block for block in parsed.blocks if block.block_type == BlockType.TABLE]

    assert len(table_blocks) == 3
    assert table_blocks[0].table.row_start == 2
    assert table_blocks[0].table.row_end == 2
    assert table_blocks[0].table.source_sheet == "metrics"
    assert table_blocks[0].to_chunk_metadata()["row_range"] == [2, 2]
    assert table_blocks[1].to_chunk_metadata()["table.markdown"].startswith("| Metric | Value |")


def test_spreadsheet_parser_extracts_xlsx_images_with_cell_anchor(tmp_path):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as WorksheetImage
    from PIL import Image

    png_path = tmp_path / "pixel.png"
    Image.new("RGB", (2, 2), color=(255, 0, 0)).save(png_path)

    xlsx_path = tmp_path / "images.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Evidence"
    worksheet["A1"] = "Metric"
    worksheet["B1"] = "Value"
    worksheet["A2"] = "Revenue"
    worksheet["B2"] = 100
    worksheet.add_image(WorksheetImage(str(png_path)), "C3")
    workbook.save(xlsx_path)

    parsed = SpreadsheetParser().parse_file(xlsx_path)
    image_blocks = [block for block in parsed.blocks if block.block_type == BlockType.IMAGE]

    assert image_blocks
    assert image_blocks[0].metadata["media.data_url"].startswith("data:image/")
    assert image_blocks[0].metadata["parser.image_extraction_route"] == "openpyxl_worksheet_image"
    assert image_blocks[0].metadata["parser.source_sheet"] == "Evidence"
    assert image_blocks[0].metadata["parser.source_row_start"] == 3
    assert image_blocks[0].metadata["parser.source_col_start"] == 3


def test_spreadsheet_parser_preserves_merged_formula_and_hyperlink_metadata(tmp_path):
    from openpyxl import Workbook

    xlsx_path = tmp_path / "rich.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Evidence"
    worksheet.merge_cells("A1:B1")
    worksheet["A1"] = "Financial Metrics"
    worksheet["A2"] = "Metric"
    worksheet["B2"] = "Value"
    worksheet["A3"] = "Revenue"
    worksheet["B3"] = 100
    worksheet["A4"] = "Source"
    worksheet["B4"] = "Report"
    worksheet["B4"].hyperlink = "https://example.com/report"
    worksheet["A5"] = "Total"
    worksheet["B5"] = "=SUM(B3:B3)"
    workbook.save(xlsx_path)

    parsed = SpreadsheetParser(chunk_rows=10).parse_file(xlsx_path)
    table = next(block for block in parsed.blocks if block.block_type == BlockType.TABLE)

    assert parsed.metadata["spreadsheet_parse_trace"]["formula_count"] == 1
    assert parsed.metadata["spreadsheet_parse_trace"]["hyperlink_count"] == 1
    assert parsed.metadata["spreadsheet_parse_trace"]["merged_range_count"] >= 1
    assert table.table.cell_spans
    assert "merged_cells" in table.table.quality_flags
    assert table.metadata["spreadsheet.formula_cells"][0]["formula"] == "=SUM(B3:B3)"
    assert table.metadata["spreadsheet.hyperlinks"][0]["target"] == "https://example.com/report"


def test_html_parser_extracts_image_blocks_and_link_metadata():
    parsed = HTMLParser().parse(
        """
        <html><body>
          <main>
            <h1>Visual Evidence</h1>
            <figure>
              <img src="data:image/png;base64,AAAA" alt="Revenue chart" width="320" height="200" />
              <figcaption><a href="https://example.com/chart">Quarterly revenue</a></figcaption>
            </figure>
          </main>
        </body></html>
        """
    )

    image = next(block for block in parsed.blocks if block.block_type == BlockType.IMAGE)

    assert parsed.metadata["html_parse_trace"]["image_count"] == 1
    assert image.text == "Revenue chart | Quarterly revenue"
    assert image.image_ref.startswith("data:image/png")
    assert image.metadata["media.data_url"].startswith("data:image/png")
    assert image.metadata["media.width"] == "320"
    assert image.metadata["html.links"][0]["href"] == "https://example.com/chart"


def test_markdown_parser_preserves_math_blocks_as_equation_blocks():
    parsed = MarkdownParser().parse(
        """
# Model

The equation below should stay intact.

$$
R_t = \\sum_i x_i
$$
"""
    )

    equations = [block for block in parsed.blocks if block.block_type == BlockType.EQUATION]

    assert parsed.metadata["markdown_parse_trace"]["equation_count"] == 1
    assert equations
    assert equations[0].layout_type == LayoutType.EQUATION
    assert equations[0].metadata["markdown.protected_range"] == "math_block"


def test_markdown_parser_extracts_html_tables_as_protected_table_blocks():
    parsed = MarkdownParser().parse(
        """
# Report

<table>
<tr><th>Metric</th><th>Value</th></tr>
<tr><td>Revenue</td><td>100</td></tr>
</table>
"""
    )

    table_blocks = [block for block in parsed.blocks if block.block_type == BlockType.TABLE]

    assert table_blocks
    assert table_blocks[0].metadata["markdown.protected_range"] == "html_table"
    assert table_blocks[0].table.html
    assert table_blocks[0].table.rows == [["Revenue", "100"]]


def test_markdown_parser_extracts_borderless_pipe_tables():
    parsed = MarkdownParser().parse(
        """
# Report

Metric | Value
Revenue | 100
Margin | 20
"""
    )

    table_blocks = [block for block in parsed.blocks if block.block_type == BlockType.TABLE]

    assert table_blocks
    assert table_blocks[0].metadata["markdown.protected_range"] == "markdown_table_borderless"
    assert table_blocks[0].table.header_rows == [["Metric", "Value"]]
    assert table_blocks[0].table.rows == [["Revenue", "100"], ["Margin", "20"]]


def test_pipeline_materializes_image_media_artifacts_into_chunk_metadata(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    png_data_url = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADUlEQVR4nGNgYGAAAAAEAAGjChXjAAAAAElFTkSuQmCC"
    )
    image_block = DocumentBlock(
        block_id="img1",
        block_type=BlockType.IMAGE,
        text="A test image used as evidence.",
        image_ref="inline-image://img1",
        metadata={
            "media.data_url": png_data_url,
            "media.mime_type": "image/png",
            "should_index": True,
            "should_cite": True,
        },
    )

    class ImageParser:
        def parse_text(self, payload, *, content_type=None):
            return ParsedDocument(
                title="Image Source",
                clean_text=image_block.text,
                content_type=content_type,
                blocks=[image_block],
                metadata={"low_content": False},
            )

        def parse_file(self, path, *, content_type=None):
            raise AssertionError("not used")

    pipeline = DocumentIngestionPipeline(
        artifact_dir=tmp_path / "artifacts",
        unified_parser=ImageParser(),
        chunker=AdaptiveEvidenceChunker(
            AdaptiveChunkConfig(
                child_target_tokens=20,
                child_min_tokens=1,
                child_max_tokens=80,
                enable_parent_child_chunks=False,
            )
        ),
    )
    candidate = SearchResultCandidate(
        title="Image Source",
        url="https://example.com/image",
        provider="unit",
        raw_content="ignored",
        metadata={"content_type": "text/plain"},
    )

    result = pipeline.ingest_candidate(candidate, store=store, source_family="local")

    assert result.error is None
    assert result.document is not None
    structured = result.document.metadata["structured_blocks"]
    artifact_path = structured[0]["metadata"]["media.artifact_path"]
    assert artifact_path.endswith(".png")
    assert (tmp_path / "artifacts" / "media" / result.document.document_id / "img1.png").exists()
    image_chunks = [chunk for chunk in result.chunks if chunk.metadata.get("image_count") == 1]
    assert image_chunks
    assert image_chunks[0].metadata["media_artifact_paths"] == [artifact_path]


def _block(
    block_id: str,
    text: str,
    *,
    section_path: list[str] | None = None,
    metadata: dict | None = None,
) -> DocumentBlock:
    return DocumentBlock(
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        text=text,
        section_path=section_path or [],
        metadata=metadata or {"should_index": True, "should_cite": True},
    )
