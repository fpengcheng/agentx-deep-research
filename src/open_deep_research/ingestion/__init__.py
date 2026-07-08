"""Full-text document ingestion pipeline for chunk-level RAG evidence."""

from open_deep_research.ingestion.block_cleaner import (
    BlockCleaningPipeline,
    BlockCleaningResult,
    CleaningDecision,
)
from open_deep_research.ingestion.canonicalize import canonicalize_url
from open_deep_research.ingestion.chunker import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    ChunkConfig,
    ChunkQuality,
    DocumentKind,
    TextChunker,
)
from open_deep_research.ingestion.chunker_router import (
    ChunkerRouter,
    ChunkerRouterConfig,
    ChunkMethod,
)
from open_deep_research.ingestion.chunker_title import (
    TableAwareChunker,
    TitleHierarchyChunker,
)
from open_deep_research.ingestion.deepdoc_adapter import DeepDocPDFParser
from open_deep_research.ingestion.document_blocks import (
    BBox,
    BlockType,
    DocumentBlock,
    LayoutType,
    ParseQualityReport,
    Position,
    TableBlock,
)
from open_deep_research.ingestion.document_pipeline import (
    DocumentIngestionPipeline,
    IngestionResult,
)
from open_deep_research.ingestion.docx_parser import DOCXParser
from open_deep_research.ingestion.fetch_observability import FetchObservability
from open_deep_research.ingestion.fetcher import DocumentFetcher, FetchResult
from open_deep_research.ingestion.html_parser import HTMLParser
from open_deep_research.ingestion.markdown_parser import MarkdownParser
from open_deep_research.ingestion.media_enhancer import (
    MediaEnhancer,
    MockMediaEnhancer,
    VlmMediaEnhancer,
)
from open_deep_research.ingestion.parser_output_adapter import (
    GenericParserOutput,
    ParserOutput,
    ParserOutputAdapter,
    get_parser_adapter,
)
from open_deep_research.ingestion.pdf_parser import PdfInspection, PDFParser, inspect_pdf
from open_deep_research.ingestion.pdf_parser_router import (
    PDFParseMethod,
    PDFParserRouter,
    PDFParserRouterConfig,
)
from open_deep_research.ingestion.snippet_fallback import write_snippet_fallback_to_store
from open_deep_research.ingestion.spreadsheet_parser import SpreadsheetParser
from open_deep_research.ingestion.text_cleaner import TextCleaner
from open_deep_research.ingestion.title_resolver import TitleResolution, TitleResolver
from open_deep_research.ingestion.unified_parser import UnifiedDocumentParser
from open_deep_research.ingestion.url_policy import (
    UrlPolicyDecision,
    decide_fetch_action,
    normalize_url,
)

__all__ = [
    "BlockType",
    "BBox",
    "BlockCleaningPipeline",
    "BlockCleaningResult",
    "CleaningDecision",
    "AdaptiveChunkConfig",
    "AdaptiveEvidenceChunker",
    "ChunkConfig",
    "ChunkMethod",
    "ChunkQuality",
    "ChunkerRouter",
    "ChunkerRouterConfig",
    "DocumentKind",
    "DocumentBlock",
    "DocumentFetcher",
    "DocumentIngestionPipeline",
    "DeepDocPDFParser",
    "DOCXParser",
    "FetchObservability",
    "FetchResult",
    "HTMLParser",
    "IngestionResult",
    "MarkdownParser",
    "MediaEnhancer",
    "MockMediaEnhancer",
    "VlmMediaEnhancer",
    "PDFParser",
    "PDFParseMethod",
    "PDFParserRouter",
    "PDFParserRouterConfig",
    "GenericParserOutput",
    "LayoutType",
    "PdfInspection",
    "ParserOutput",
    "ParserOutputAdapter",
    "ParseQualityReport",
    "Position",
    "SpreadsheetParser",
    "TableBlock",
    "TextChunker",
    "TextCleaner",
    "TableAwareChunker",
    "TitleHierarchyChunker",
    "TitleResolution",
    "TitleResolver",
    "UnifiedDocumentParser",
    "canonicalize_url",
    "UrlPolicyDecision",
    "decide_fetch_action",
    "normalize_url",
    "inspect_pdf",
    "get_parser_adapter",
    "write_snippet_fallback_to_store",
]
