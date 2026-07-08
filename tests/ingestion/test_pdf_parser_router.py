import fitz

from open_deep_research.ingestion import (
    BlockType,
    ChunkConfig,
    PDFParser,
    PDFParserRouter,
    TextChunker,
    inspect_pdf,
)


def test_pdf_parser_preserves_page_numbers_into_chunks(tmp_path):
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
    assert {block.page_num for block in parsed.blocks} == {1, 2}
    assert {chunk.page_num for chunk in chunks} == {1, 2}


def test_pdf_parser_router_records_two_column_warning_and_filters_headers(tmp_path):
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
    trace = parsed.metadata["pdf_parse_trace"]

    assert inspection.likely_two_column is True
    assert inspection.likely_scientific_paper is True
    assert trace["selected_parser"] == "pymupdf_blocks"
    assert "likely_two_column_reading_order_risk" in trace["warnings"]
    assert {attempt["parser"] for attempt in trace["parser_attempts"]} == {"pymupdf_blocks"}
    assert any(block.page_num == 1 for block in parsed.blocks)
    assert any(block.block_type == BlockType.HEADER_FOOTER for block in parsed.blocks)
    assert "Running Header" not in parsed.clean_text


def test_pdf_inspection_flags_scanned_or_empty_pdf(tmp_path):
    pdf_path = tmp_path / "scanned.pdf"
    document = fitz.open()
    document.new_page(width=400, height=400)
    document.new_page(width=400, height=400)
    document.save(pdf_path)
    document.close()

    inspection = inspect_pdf(pdf_path)
    parsed = PDFParserRouter().parse_file(pdf_path)
    trace = parsed.metadata["pdf_parse_trace"]

    assert inspection.empty_page_ratio == 1.0
    assert inspection.likely_scanned is True
    assert "likely_scanned_or_low_text_pdf" in trace["warnings"]
    assert {attempt["parser"] for attempt in trace["parser_attempts"]} == {"pymupdf_blocks"}
