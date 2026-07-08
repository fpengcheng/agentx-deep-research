from datetime import UTC, datetime

from open_deep_research.evidence import DocumentRecord
from open_deep_research.ingestion.chunker import AdaptiveChunkConfig, AdaptiveEvidenceChunker
from open_deep_research.ingestion.deepdoc_adapter import DeepDocPDFParser
from open_deep_research.ingestion.document_blocks import BlockType
from open_deep_research.ingestion.parser_output_adapter import ParserOutputAdapter
from open_deep_research.ingestion.retrieval_text_builder import RetrievalTextBuilder


def test_deepdoc_adapter_recovers_formula_like_figures_as_equations():
    parser = DeepDocPDFParser()
    item = parser._normalize_raw_item(
        {
            "index": 0,
            "layout_type": "figure",
            "text": "(8)\n[ a11 a12 ][ x1 ] = [ b1 ]\n[ a21 a22 ][ x2 ] = [ b2 ]",
            "page_number": 1,
            "x0": 10,
            "x1": 100,
            "top": 20,
            "bottom": 80,
        }
    )

    blocks = ParserOutputAdapter().adapt([item], document_id="DOC_eq")

    assert blocks[0].block_type == BlockType.EQUATION
    assert blocks[0].layout_type.value == "equation"
    assert blocks[0].metadata["parser.equation_detected"] is True


def test_adaptive_chunker_marks_equation_chunks_for_retrieval_text():
    item = {
        "index": 0,
        "doc_type_kwd": "equation",
        "layout_type": "equation",
        "text": "AX = B where X is the unknown vector.",
        "page_number": 1,
        "x0": 10,
        "x1": 100,
        "top": 20,
        "bottom": 80,
    }
    blocks = ParserOutputAdapter().adapt([item], document_id="DOC_eq")
    chunks = AdaptiveEvidenceChunker(
        AdaptiveChunkConfig(enable_parent_child_chunks=False)
    ).chunk_blocks(document_id="DOC_eq", blocks=blocks)

    assert chunks
    assert chunks[0].metadata["equation_count"] == 1
    assert "equation" in chunks[0].metadata["block_types"]

    document = DocumentRecord(
        document_id="DOC_eq",
        canonical_url="file://equation.pdf",
        original_url="file://equation.pdf",
        title="Equation Test",
        domain="local",
        source_family="local",
        fetched_at=datetime.now(UTC).isoformat(),
        content_type="application/pdf",
        content_hash="hash",
        parser_version="test",
        credibility_score=1.0,
        source_constraint_score=1.0,
    )
    retrieval_text = RetrievalTextBuilder().build(document=document, chunk=chunks[0]).fts_text
    assert "equation" in retrieval_text
    assert "formula" in retrieval_text
