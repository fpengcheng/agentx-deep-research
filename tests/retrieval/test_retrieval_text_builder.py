from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord
from open_deep_research.ingestion.retrieval_text_builder import RetrievalTextBuilder
from open_deep_research.retrieval.tokenizer import AgentXRetrievalTokenizer
from open_deep_research.retrieval_text_fields import (
    embedding_text_for_chunk,
    fts_text_for_chunk,
)


def _document() -> DocumentRecord:
    return DocumentRecord(
        document_id="DOC_builder",
        title="AI Benchmark Report",
        fetched_at="2026-07-07T00:00:00Z",
        content_hash="hash-builder",
        parser_version="test",
        source_family="academic_preprint",
        source_quality_tier="high",
    )


def _chunk() -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id="DOC_builder_C0001",
        document_id="DOC_builder",
        text="This section compares model accuracy and latency across three systems.",
        section_title="摘要",
        token_count=10,
        chunk_hash="chunk-hash-builder",
        created_at="2026-07-07T00:00:00Z",
        metadata={
            "block_types": ["abstract", "table"],
            "table_columns": ["model", "accuracy", "latency"],
            "caption_texts": ["Table 1. System comparison"],
        },
    )


def test_agentx_retrieval_tokenizer_keeps_cjk_fine_tokens_and_numbers():
    tokens = AgentXRetrievalTokenizer().tokenize("摘要对比 Qwen3-VL 2026 年准确率 98.5%")

    assert "qwen3-vl" in tokens.tokens
    assert "2026" in tokens.tokens
    assert "98.5%" in tokens.tokens
    assert "摘要对比" in tokens.tokens
    assert "摘要" in tokens.fine_tokens
    assert "对比" in tokens.fine_tokens


def test_retrieval_text_builder_keeps_display_text_separate_from_retrieval_fields():
    document = _document()
    chunk = _chunk()

    [enriched] = RetrievalTextBuilder().attach_to_chunks(
        document=document,
        chunks=[chunk],
    )

    assert enriched.text == chunk.text
    payload = enriched.metadata["retrieval_text"]
    assert payload["display_text"] == chunk.text
    assert payload["embedding_text_hash"]
    assert payload["fts_text_hash"]
    assert "Document: AI Benchmark Report" in embedding_text_for_chunk(enriched)
    assert "Table columns: model, accuracy, latency" in embedding_text_for_chunk(
        enriched
    )
    assert "摘要" in fts_text_for_chunk(enriched)
    assert "abstract" in payload["important_terms"]
    assert "table" in payload["important_terms"]
    assert "accuracy" in payload["token_features"]["table_tks"]
