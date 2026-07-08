"""Evidence retrieval, storage, and compression helpers."""

from open_deep_research.evidence.chunker import chunk_search_results, chunk_text
from open_deep_research.evidence.citation_contract import (
    citation_rejection_reason,
    get_child_chunk_ids,
    get_chunk_id,
    get_metadata,
    is_parent_chunk,
    should_cite_chunk,
)
from open_deep_research.evidence.compression_trace import write_compression_trace
from open_deep_research.evidence.compressor import (
    ChunkCompressionResult,
    compress_chunks,
    compress_evidence,
    estimate_tokens,
)
from open_deep_research.evidence.document_models import (
    ChunkEmbeddingRecord,
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    RetrievalEventRecord,
)
from open_deep_research.evidence.embedding import (
    cosine_similarity,
    mock_embed_text,
    mock_embed_texts,
    rank_by_similarity,
)
from open_deep_research.evidence.embeddings import (
    BaseEmbeddingProvider,
    MockEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    create_embedding_provider,
    create_fallback_embedding_provider,
    embed_with_fallback,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.evidence.mmr import mmr_select
from open_deep_research.evidence.provider_router import ProviderRouter
from open_deep_research.evidence.quality import (
    aggregate_task_evidence_quality,
    build_evidence_summary_by_task,
    build_writer_evidence_blocks,
    determine_initial_evidence_quality,
)
from open_deep_research.evidence.retrieval_trace import (
    build_evidence_summary,
    write_evidence_summary,
    write_retrieval_trace,
)
from open_deep_research.evidence.schema import (
    CompressionResult,
    Evidence,
    EvidenceCandidate,
    RetrievalResult,
    SearchResult,
)
from open_deep_research.evidence.search_provider import (
    DuckDuckGoSearchProvider,
    LocalMockSearchProvider,
    SearchProvider,
    TavilySearchProvider,
    make_search_provider,
)
from open_deep_research.evidence.source_gate import (
    SourceGateDecision,
    SourceGateRejectReason,
    effective_source_constraint_score,
    explain_chunk_writer_eligibility,
    explain_evidence_row_writer_eligibility,
    is_chunk_writer_eligible,
    is_evidence_row_writer_eligible,
)
from open_deep_research.evidence.sufficiency import (
    SufficiencyResult,
    check_task_sufficiency,
)

__all__ = [
    "CompressionResult",
    "BaseEmbeddingProvider",
    "ChunkEmbeddingRecord",
    "ChunkCompressionResult",
    "ChunkScoreRecord",
    "ClaimRecord",
    "ClaimSupportRecord",
    "DocumentRecord",
    "DuckDuckGoSearchProvider",
    "Evidence",
    "EvidenceCandidate",
    "EvidenceChunkRecord",
    "EvidenceStore",
    "LocalMockSearchProvider",
    "MockEmbeddingProvider",
    "OpenAICompatibleEmbeddingProvider",
    "ProviderRouter",
    "RetrievalResult",
    "RetrievalEventRecord",
    "SearchProvider",
    "SearchResult",
    "SourceGateDecision",
    "SourceGateRejectReason",
    "SufficiencyResult",
    "TavilySearchProvider",
    "build_evidence_summary",
    "build_evidence_summary_by_task",
    "build_writer_evidence_blocks",
    "citation_rejection_reason",
    "chunk_search_results",
    "chunk_text",
    "compress_chunks",
    "compress_evidence",
    "cosine_similarity",
    "determine_initial_evidence_quality",
    "check_task_sufficiency",
    "create_embedding_provider",
    "create_fallback_embedding_provider",
    "effective_source_constraint_score",
    "explain_chunk_writer_eligibility",
    "explain_evidence_row_writer_eligibility",
    "get_child_chunk_ids",
    "get_chunk_id",
    "get_metadata",
    "is_parent_chunk",
    "mock_embed_text",
    "mock_embed_texts",
    "embed_with_fallback",
    "estimate_tokens",
    "is_chunk_writer_eligible",
    "is_evidence_row_writer_eligible",
    "make_search_provider",
    "mmr_select",
    "rank_by_similarity",
    "should_cite_chunk",
    "aggregate_task_evidence_quality",
    "write_compression_trace",
    "write_evidence_summary",
    "write_retrieval_trace",
]
