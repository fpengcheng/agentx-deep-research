"""End-to-end ingestion from search candidate to document-backed chunks."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from open_deep_research.evidence.document_models import (
    DocumentRecord,
    EvidenceChunkRecord,
    SourceFamily,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.ingestion.block_cleaner import BlockCleaningPipeline
from open_deep_research.ingestion.canonicalize import canonicalize_url
from open_deep_research.ingestion.chunker import TextChunker
from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock
from open_deep_research.ingestion.fetcher import DocumentFetcher
from open_deep_research.ingestion.html_parser import HTMLParser, ParsedDocument
from open_deep_research.ingestion.media_enhancer import MediaEnhancer, MockMediaEnhancer
from open_deep_research.ingestion.normalization import StrongNormalizationPipeline
from open_deep_research.ingestion.parser_output_adapter import ParserOutputAdapter
from open_deep_research.ingestion.pdf_parser import PDFParser
from open_deep_research.ingestion.pdf_parser_router import PDFParserRouter, PDFParserRouterConfig
from open_deep_research.ingestion.retrieval_text_builder import RetrievalTextBuilder
from open_deep_research.ingestion.text_cleaner import TextCleaner
from open_deep_research.ingestion.unified_parser import UnifiedDocumentParser
from open_deep_research.retrieval.providers.base import SearchResultCandidate

VALID_SOURCE_FAMILIES = set(SourceFamily.__args__)


class ChunkerLike(Protocol):
    """Chunker interface supported by the ingestion pipeline."""

    def chunk(
        self,
        *,
        document_id: str,
        text: str,
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]: ...

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]: ...


@dataclass
class IngestionResult:
    """Outcome of ingesting one candidate document."""

    document: DocumentRecord | None
    chunks: list[EvidenceChunkRecord]
    error: str | None = None
    used_cached_document: bool = False
    metadata: dict = field(default_factory=dict)


class DocumentIngestionPipeline:
    """Fetch, parse, clean, chunk, and persist document-level evidence."""

    def __init__(
        self,
        *,
        artifact_dir: str | Path = "data/evidence/artifacts",
        trace_dir: str | Path | None = None,
        fetcher: DocumentFetcher | None = None,
        html_parser: HTMLParser | None = None,
        pdf_parser: PDFParser | None = None,
        pdf_router_config: PDFParserRouterConfig | None = None,
        cleaner: TextCleaner | None = None,
        block_cleaner: BlockCleaningPipeline | None = None,
        chunker: ChunkerLike | None = None,
        parser_adapter: ParserOutputAdapter | None = None,
        unified_parser: UnifiedDocumentParser | None = None,
        enable_deepdoc_parser: bool = True,
        enable_block_cleaning: bool = True,
        block_cleaning_mode: str = "strong",
        enable_strong_normalization: bool = True,
        normalizer: StrongNormalizationPipeline | None = None,
        enable_vlm_media_enhancement: bool = False,
        media_enhancer: MediaEnhancer | None = None,
        retrieval_text_builder: RetrievalTextBuilder | None = None,
    ) -> None:
        self.artifact_dir = Path(artifact_dir)
        self.trace_dir = Path(trace_dir) if trace_dir is not None else self.artifact_dir.parent
        self.clean_dir = self.artifact_dir / "clean"
        self.media_dir = self.artifact_dir / "media"
        self.clean_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.fetcher = fetcher or DocumentFetcher(artifact_dir=self.artifact_dir)
        self.html_parser = html_parser or HTMLParser()
        self.pdf_parser = pdf_parser or PDFParserRouter(pdf_router_config)
        self.cleaner = cleaner or TextCleaner()
        self.block_cleaner = block_cleaner or BlockCleaningPipeline(mode=block_cleaning_mode)
        self.block_cleaning_mode = block_cleaning_mode
        self.enable_block_cleaning = enable_block_cleaning
        self.enable_strong_normalization = enable_strong_normalization
        self.normalizer = normalizer or StrongNormalizationPipeline()
        self.enable_vlm_media_enhancement = enable_vlm_media_enhancement
        self.media_enhancer = media_enhancer or MockMediaEnhancer()
        self.retrieval_text_builder = retrieval_text_builder or RetrievalTextBuilder()
        self.chunker = chunker or TextChunker()
        self.parser_adapter = parser_adapter
        self.unified_parser = unified_parser or UnifiedDocumentParser(
            html_parser=self.html_parser,
            pdf_parser=self.pdf_parser,
            enable_deepdoc_pdf=enable_deepdoc_parser,
        )

    def ingest_candidate(
        self,
        candidate: SearchResultCandidate,
        *,
        store: EvidenceStore,
        source_family: str | None = None,
    ) -> IngestionResult:
        """Ingest one candidate into document/chunk tables."""

        canonical_url_value = canonicalize_url(candidate.url)
        if canonical_url_value:
            cached = store.get_document_by_url(canonical_url_value)
            if cached:
                cached_chunks = store.get_chunks_by_document(cached.document_id)
                if cached_chunks:
                    self._write_ingestion_trace(
                        candidate=candidate,
                        canonical_url=canonical_url_value,
                        document=cached,
                        chunks=cached_chunks,
                        content_type=cached.content_type,
                        error=None,
                        used_cached_document=True,
                    )
                    self._write_chunk_quality_trace(
                        document=cached,
                        chunks=cached_chunks,
                        used_cached_document=True,
                    )
                    return IngestionResult(
                        document=cached,
                        chunks=cached_chunks,
                        used_cached_document=True,
                        metadata={"cache_key": "canonical_url"},
                    )

        parsed, content_type, fetched_at, raw_path, error, fetch_trace = self._load_and_parse_candidate(
            candidate,
            canonical_url_value,
        )
        if error:
            self._write_ingestion_trace(
                candidate=candidate,
                canonical_url=canonical_url_value,
                document=None,
                chunks=[],
                content_type=content_type,
                error=error,
                used_cached_document=False,
                fetch_trace=fetch_trace,
            )
            return IngestionResult(
                document=None,
                chunks=[],
                error=error,
                metadata={"fetch_trace": fetch_trace},
            )

        return self._persist_parsed_candidate(
            candidate=candidate,
            canonical_url_value=canonical_url_value,
            parsed=parsed,
            content_type=content_type or parsed.content_type,
            fetched_at=fetched_at,
            raw_path=raw_path,
            fetch_trace=fetch_trace,
            store=store,
            source_family=source_family,
        )

    def ingest_local_file(
        self,
        candidate: SearchResultCandidate,
        *,
        local_path: str | Path,
        content_type: str,
        store: EvidenceStore,
        source_family: str | None = None,
    ) -> IngestionResult:
        """Ingest a local file using the existing parser/chunker pipeline."""

        fetched_at = datetime.now(UTC).isoformat()
        local_path = Path(local_path)
        try:
            parsed = self.unified_parser.parse_file(local_path, content_type=content_type)
        except Exception as exc:
            fetch_trace = {
                "url": candidate.url,
                "final_url": candidate.url,
                "status_code": None,
                "content_type": content_type,
                "raw_size_bytes": local_path.stat().st_size if local_path.exists() else None,
                "fetch_time_ms": 0,
                "cache_hit": False,
                "retry_count": 0,
                "timeout": False,
                "oversized_document": False,
                "max_size_bytes": None,
                "failure_reason": str(exc),
                "fetch_channel": "local_file",
                "error_type": "parse_error",
            }
            return IngestionResult(
                document=None,
                chunks=[],
                error=str(exc),
                metadata={"fetch_trace": fetch_trace},
            )
        fetch_trace = {
            "url": candidate.url,
            "final_url": candidate.url,
            "status_code": None,
            "content_type": content_type,
            "raw_size_bytes": local_path.stat().st_size if local_path.exists() else None,
            "fetch_time_ms": 0,
            "cache_hit": False,
            "retry_count": 0,
            "timeout": False,
            "oversized_document": False,
            "max_size_bytes": None,
            "failure_reason": None,
            "fetch_channel": "local_file",
            "error_type": None,
        }
        return self._persist_parsed_candidate(
            candidate=candidate,
            canonical_url_value=None,
            parsed=parsed,
            content_type=content_type,
            fetched_at=fetched_at,
            raw_path=str(local_path),
            fetch_trace=fetch_trace,
            store=store,
            source_family=source_family,
        )

    def _persist_parsed_candidate(
        self,
        *,
        candidate: SearchResultCandidate,
        canonical_url_value: str | None,
        parsed: ParsedDocument,
        content_type: str | None,
        fetched_at: str,
        raw_path: str | None,
        fetch_trace: dict,
        store: EvidenceStore,
        source_family: str | None,
    ) -> IngestionResult:
        parsed = self._adapt_parsed_document(
            parsed=parsed,
            source_url=canonical_url_value or candidate.url,
        )
        parsed = self._enhance_media_blocks(
            parsed,
            document_path=raw_path,
            content_type=content_type,
        )
        parsed = self._normalize_blocks(
            parsed,
            source_url=canonical_url_value or candidate.url,
        )

        cleaned_blocks = self._clean_blocks(parsed.blocks, parsed=parsed)
        cleaned_text = (
            "\n\n".join(block.text for block in cleaned_blocks).strip()
            if cleaned_blocks
            else self.cleaner.clean(parsed.clean_text)
        )
        error_page_reason = self._network_error_page_reason(
            text=cleaned_text,
            parsed=parsed,
            fetch_trace=fetch_trace,
            source_url=canonical_url_value or candidate.url,
        )
        if error_page_reason:
            fetch_trace = {
                **fetch_trace,
                "failure_reason": error_page_reason,
                "error_type": "fetch_error_page",
            }
            self._write_ingestion_trace(
                candidate=candidate,
                canonical_url=canonical_url_value,
                document=None,
                chunks=[],
                content_type=content_type or parsed.content_type,
                error=error_page_reason,
                used_cached_document=False,
                fetch_trace=fetch_trace,
            )
            return IngestionResult(
                document=None,
                chunks=[],
                error=error_page_reason,
                metadata={"fetch_trace": fetch_trace},
            )
        if not cleaned_text:
            self._write_ingestion_trace(
                candidate=candidate,
                canonical_url=canonical_url_value,
                document=None,
                chunks=[],
                content_type=content_type or parsed.content_type,
                error="No clean text extracted from candidate.",
                used_cached_document=False,
                fetch_trace=fetch_trace,
            )
            return IngestionResult(
                document=None,
                chunks=[],
                error="No clean text extracted from candidate.",
                metadata={"fetch_trace": fetch_trace},
            )

        content_hash = hashlib.sha256(cleaned_text.encode("utf-8")).hexdigest()
        cached_by_hash = store.get_document_by_hash(content_hash)
        if cached_by_hash:
            cached_chunks = store.get_chunks_by_document(cached_by_hash.document_id)
            if cached_chunks:
                self._write_ingestion_trace(
                    candidate=candidate,
                    canonical_url=canonical_url_value,
                    document=cached_by_hash,
                    chunks=cached_chunks,
                    content_type=cached_by_hash.content_type,
                    error=None,
                    used_cached_document=True,
                )
                self._write_chunk_quality_trace(
                    document=cached_by_hash,
                    chunks=cached_chunks,
                    used_cached_document=True,
                )
                return IngestionResult(
                    document=cached_by_hash,
                    chunks=cached_chunks,
                    used_cached_document=True,
                    metadata={"cache_key": "content_hash"},
                )

        document_id = self._document_id(canonical_url_value or candidate.url, content_hash)
        cleaned_blocks = self._materialize_media_artifacts(
            blocks=cleaned_blocks,
            document_id=document_id,
        )
        parsed.metadata["structured_blocks"] = [block.to_dict() for block in cleaned_blocks]
        clean_text_path = self._write_clean_text(document_id, cleaned_text)
        source_constraint_score = self._source_constraint_score(candidate.metadata)
        source_family_value = self._coerce_source_family(source_family or candidate.source_family_hint)
        source_constraint_violation = bool(
            candidate.metadata.get("source_constraint_violation", False)
        )
        metadata_warnings = self._metadata_warnings(
            parsed=parsed,
            fetch_trace=fetch_trace,
            source_constraint_violation=source_constraint_violation,
        )
        citation_safe = self._citation_safe(
            candidate=candidate,
            parsed=parsed,
            fetch_trace=fetch_trace,
            source_family=source_family_value,
            source_constraint_score=source_constraint_score,
            metadata_warnings=metadata_warnings,
        )
        source_quality_tier = self._source_quality_tier(
            candidate=candidate,
            source_family=source_family_value,
            citation_safe=citation_safe,
        )
        language = self._language(candidate.metadata, parsed.metadata)
        classification_confidence = self._classification_confidence(
            source_family=source_family_value,
            candidate_metadata=candidate.metadata,
        )
        classification_reason = self._classification_reason(
            source_family=source_family_value,
            candidate=candidate,
        )
        document = DocumentRecord(
            document_id=document_id,
            canonical_url=canonical_url_value,
            original_url=candidate.url,
            title=candidate.title or parsed.title,
            domain=self._domain(canonical_url_value or candidate.url),
            source_family=source_family_value,
            publisher=self._domain(canonical_url_value or candidate.url),
            published_at=candidate.published_at,
            fetched_at=fetched_at,
            content_type=content_type or parsed.content_type,
            content_hash=content_hash,
            parser_version=self._parser_version(content_type or parsed.content_type, parsed=parsed),
            raw_path=raw_path,
            clean_text_path=str(clean_text_path),
            source_constraint_score=source_constraint_score,
            citation_safe=citation_safe,
            source_quality_tier=source_quality_tier,
            language=language,
            classification_confidence=classification_confidence,
            classification_reason=classification_reason,
            metadata_warnings=metadata_warnings,
            metadata={
                **parsed.metadata,
                "candidate_provider": candidate.provider,
                "candidate_snippet": candidate.snippet,
                "candidate_metadata": candidate.metadata,
                "source_constraint_score": source_constraint_score,
                "source_constraint_violation": source_constraint_violation,
                "citation_safe": citation_safe,
                "source_quality_tier": source_quality_tier,
                "language": language,
                "classification_confidence": classification_confidence,
                "classification_reason": classification_reason,
                "metadata_warnings": metadata_warnings,
                "fetch_trace": fetch_trace,
            },
        )
        chunk_metadata = {
            "canonical_url": canonical_url_value,
            "title": document.title,
            "content_type": document.content_type,
            "low_content": parsed.metadata.get("low_content", False),
            "parse_quality": parsed.metadata.get("parse_quality"),
            "pdf_parse_trace": parsed.metadata.get("pdf_parse_trace"),
            "citation_safe": document.citation_safe,
            "source_quality_tier": document.source_quality_tier,
            "language": document.language,
        }
        if cleaned_blocks:
            chunks = self.chunker.chunk_blocks(
                document_id=document.document_id,
                blocks=cleaned_blocks,
                metadata=chunk_metadata,
            )
        else:
            chunks = self.chunker.chunk(
                document_id=document.document_id,
                text=cleaned_text,
                metadata=chunk_metadata,
            )
        toc_entries = self._build_toc_entries(parsed=parsed, blocks=cleaned_blocks)
        if toc_entries:
            document.metadata["toc_entries"] = self._link_toc_entries_to_chunks(
                toc_entries=toc_entries,
                chunks=chunks,
            )
        chunks = self.retrieval_text_builder.attach_to_chunks(
            document=document,
            chunks=chunks,
        )
        store.write_document(document)
        store.write_chunks(chunks)
        self._write_ingestion_trace(
            candidate=candidate,
            canonical_url=canonical_url_value,
            document=document,
            chunks=chunks,
            content_type=content_type or parsed.content_type,
            error=None,
            used_cached_document=False,
            fetch_trace=fetch_trace,
        )
        self._write_chunk_quality_trace(
            document=document,
            chunks=chunks,
            used_cached_document=False,
        )
        return IngestionResult(document=document, chunks=chunks)

    def _write_ingestion_trace(
        self,
        *,
        candidate: SearchResultCandidate,
        canonical_url: str | None,
        document: DocumentRecord | None,
        chunks: list[EvidenceChunkRecord],
        content_type: str | None,
        error: str | None,
        used_cached_document: bool,
        fetch_trace: dict | None = None,
    ) -> None:
        fetch_trace = dict(fetch_trace or self._document_fetch_trace(document))
        if used_cached_document:
            fetch_trace["cache_hit"] = True
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "url": candidate.url,
            "canonical_url": canonical_url,
            "provider": candidate.provider,
            "source_family_hint": candidate.source_family_hint,
            "document_id": document.document_id if document else None,
            "content_type": content_type,
            "parser_version": document.parser_version if document else None,
            "document_title": document.title if document else candidate.title,
            "document_domain": document.domain if document else self._domain(canonical_url or candidate.url),
            "document_source_family": document.source_family if document else None,
            "citation_safe": document.citation_safe if document else None,
            "source_quality_tier": document.source_quality_tier if document else None,
            "language": document.language if document else None,
            "classification_confidence": (
                document.classification_confidence if document else None
            ),
            "classification_reason": document.classification_reason if document else None,
            "metadata_warnings": document.metadata_warnings if document else None,
            "used_cached_document": used_cached_document,
            "fetch_trace": fetch_trace,
            "fetch_time_ms": fetch_trace.get("fetch_time_ms"),
            "raw_size_bytes": fetch_trace.get("raw_size_bytes"),
            "cache_hit": bool(fetch_trace.get("cache_hit", used_cached_document)),
            "status": "failed" if error else "success",
            "error": error,
            "chunk_count": len(chunks),
            "chunk_ids": [chunk.chunk_id for chunk in chunks],
            "parse_quality": (document.metadata.get("parse_quality") if document else None),
            "pdf_parse_trace": (document.metadata.get("pdf_parse_trace") if document else None),
            "low_content": bool(document.metadata.get("low_content")) if document else None,
        }
        self._append_trace_record(self.trace_dir / "ingestion_trace.json", record)

    def _write_chunk_quality_trace(
        self,
        *,
        document: DocumentRecord,
        chunks: list[EvidenceChunkRecord],
        used_cached_document: bool,
    ) -> None:
        records = []
        for chunk in chunks:
            quality = chunk.metadata.get("quality")
            quality_low_content = (
                bool(quality.get("low_content", False))
                if isinstance(quality, dict)
                else False
            )
            records.append(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "document_id": document.document_id,
                    "chunk_id": chunk.chunk_id,
                    "chunk_level": chunk.metadata.get("chunk_level"),
                    "retrieval_role": chunk.metadata.get("retrieval_role"),
                    "token_count": chunk.token_count,
                    "section_title": chunk.section_title,
                    "section_path": chunk.metadata.get("section_path"),
                    "page_num": chunk.page_num,
                    "page_range": chunk.metadata.get("page_range"),
                    "table_count": int(chunk.metadata.get("table_count") or 0),
                    "parent_chunk_id": chunk.metadata.get("parent_chunk_id"),
                    "child_chunk_ids": chunk.metadata.get("child_chunk_ids"),
                    "used_cached_document": used_cached_document,
                    "quality": quality if isinstance(quality, dict) else {},
                    "low_content": bool(
                        chunk.metadata.get("low_content") or quality_low_content
                    ),
                }
            )
        self._append_trace_records(self.trace_dir / "chunk_quality_trace.json", records)

    @staticmethod
    def _network_error_page_reason(
        *,
        text: str,
        parsed: ParsedDocument,
        fetch_trace: dict,
        source_url: str | None,
    ) -> str | None:
        """Classify network/CDN error pages returned as parseable text."""

        channel = str(fetch_trace.get("fetch_channel") or "").lower()
        if channel == "local_file":
            return None
        final_url = str(fetch_trace.get("final_url") or source_url or "").lower()
        title = str(parsed.title or "").strip().lower()
        body = " ".join((text or "").strip().lower().split())
        sample = " ".join(part for part in (title, body[:3000], final_url) if part)
        if not sample:
            return None

        if "errors.edgesuite.net" in sample:
            return "fetch_error_page:akamai_access_denied"
        if "access denied" in sample and "reference #" in sample and len(body) < 4000:
            return "fetch_error_page:access_denied"
        if "you don't have permission to access" in sample and len(body) < 4000:
            return "fetch_error_page:access_denied"
        if "the requested url was rejected" in sample and len(body) < 4000:
            return "fetch_error_page:request_rejected"
        if "please enable cookies" in sample and "access" in sample and len(body) < 4000:
            return "fetch_error_page:cookie_or_bot_challenge"
        if "captcha" in sample and len(body) < 4000:
            return "fetch_error_page:captcha"
        return None

    @staticmethod
    def _append_trace_record(path: Path, record: dict) -> None:
        DocumentIngestionPipeline._append_trace_records(path, [record])

    @staticmethod
    def _append_trace_records(path: Path, records: list[dict]) -> None:
        if not records:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        existing: list[dict] = []
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, list):
                    existing = payload
            except json.JSONDecodeError:
                existing = []
        path.write_text(
            json.dumps([*existing, *records], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _clean_blocks(
        self,
        blocks: list[DocumentBlock],
        *,
        parsed: ParsedDocument | None = None,
    ) -> list[DocumentBlock]:
        if not blocks:
            return []
        if not self.enable_block_cleaning:
            cleaned: list[DocumentBlock] = []
            for block in blocks:
                clean_text = self.cleaner.clean(block.text)
                if clean_text:
                    cleaned.append(block)
            return cleaned
        result = self.block_cleaner.clean_blocks(blocks)
        if parsed is not None:
            trace = result.trace()
            parsed.metadata["cleaning_trace"] = trace
            parsed.metadata["structured_blocks"] = [block.to_dict() for block in result.blocks]
        return result.blocks

    def _normalize_blocks(
        self,
        parsed: ParsedDocument,
        *,
        source_url: str | None,
    ) -> ParsedDocument:
        if not self.enable_strong_normalization or not parsed.blocks:
            return parsed
        result = self.normalizer.normalize(
            parsed.blocks,
            source_url=source_url,
            parser_name=str(parsed.metadata.get("parser_name") or parsed.content_type or "unknown"),
        )
        parsed.blocks = result.blocks
        parsed.metadata["normalization_trace"] = result.trace
        parsed.metadata["normalization_version"] = result.trace.get("version")
        parsed.metadata["structured_blocks"] = [block.to_dict() for block in result.blocks]
        return parsed

    def _materialize_media_artifacts(
        self,
        *,
        blocks: list[DocumentBlock],
        document_id: str,
    ) -> list[DocumentBlock]:
        """Normalize parser media payloads to stable artifact paths."""

        if not blocks:
            return blocks

        from dataclasses import replace

        materialized: list[DocumentBlock] = []
        document_media_dir = self.media_dir / document_id
        for block in blocks:
            metadata = dict(block.metadata)
            has_media_payload = any(
                metadata.get(key)
                for key in (
                    "media.artifact_path",
                    "image_path",
                    "image_bytes",
                    "image_data_url",
                    "media.data_url",
                )
            )
            if block.block_type not in {BlockType.IMAGE, BlockType.TABLE} and not has_media_payload:
                materialized.append(block)
                continue

            existing_path = metadata.get("media.artifact_path") or metadata.get("image_path")
            raw_bytes = metadata.get("image_bytes")
            data_url = metadata.get("image_data_url") or metadata.get("media.data_url")
            artifact_path: str | None = None

            if existing_path:
                artifact_path = self._copy_media_path(
                    existing_path=str(existing_path),
                    target_dir=document_media_dir,
                    block_id=block.block_id,
                )
            elif isinstance(raw_bytes, bytes):
                artifact_path = self._write_media_bytes(
                    payload=raw_bytes,
                    target_dir=document_media_dir,
                    block_id=block.block_id,
                    suffix=self._media_suffix(metadata),
                )
            elif isinstance(data_url, str) and data_url.startswith("data:image/"):
                artifact_path = self._write_data_url_media(
                    data_url=data_url,
                    target_dir=document_media_dir,
                    block_id=block.block_id,
                )

            if artifact_path:
                metadata["media.artifact_path"] = artifact_path
                metadata["image_path"] = artifact_path
                metadata.pop("media.data_url", None)
                metadata.pop("image_data_url", None)
                metadata.pop("image_bytes", None)
                metadata.setdefault("media.mime_type", self._mime_type_from_path(artifact_path))
                image_ref = block.image_ref or f"media://{document_id}/{Path(artifact_path).name}"
                metadata.setdefault("media.ref", image_ref)
                materialized.append(replace(block, image_ref=image_ref, metadata=metadata))
            else:
                materialized.append(block)
        return materialized

    @staticmethod
    def _copy_media_path(*, existing_path: str, target_dir: Path, block_id: str) -> str:
        source = Path(existing_path)
        if not source.exists():
            return existing_path
        target_dir.mkdir(parents=True, exist_ok=True)
        suffix = source.suffix or ".png"
        target = target_dir / f"{block_id}{suffix}"
        if source.resolve() != target.resolve():
            shutil.copyfile(source, target)
        return str(target)

    @staticmethod
    def _write_media_bytes(
        *,
        payload: bytes,
        target_dir: Path,
        block_id: str,
        suffix: str,
    ) -> str:
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{block_id}{suffix}"
        target.write_bytes(payload)
        return str(target)

    @classmethod
    def _write_data_url_media(
        cls,
        *,
        data_url: str,
        target_dir: Path,
        block_id: str,
    ) -> str | None:
        import base64

        try:
            header, encoded = data_url.split(",", 1)
            suffix = ".jpg" if "jpeg" in header.lower() else ".png"
            payload = base64.b64decode(encoded)
        except Exception:
            return None
        return cls._write_media_bytes(
            payload=payload,
            target_dir=target_dir,
            block_id=block_id,
            suffix=suffix,
        )

    @staticmethod
    def _media_suffix(metadata: dict) -> str:
        mime_type = str(metadata.get("media.mime_type") or metadata.get("image_mime_type") or "").lower()
        if "jpeg" in mime_type or "jpg" in mime_type:
            return ".jpg"
        if "webp" in mime_type:
            return ".webp"
        return ".png"

    @staticmethod
    def _mime_type_from_path(path: str) -> str:
        suffix = Path(path).suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            return "image/jpeg"
        if suffix == ".webp":
            return "image/webp"
        return "image/png"

    def _load_and_parse_candidate(
        self,
        candidate: SearchResultCandidate,
        canonical_url_value: str | None,
    ) -> tuple[ParsedDocument, str | None, str, str | None, str | None, dict]:
        fetched_at = datetime.now(UTC).isoformat()
        metadata_content_type = candidate.metadata.get("content_type")
        if candidate.raw_content is not None and self._should_parse_raw_content(candidate):
            content_type = metadata_content_type or self._guess_content_type(candidate.url)
            parsed = self.unified_parser.parse_text(candidate.raw_content, content_type=content_type)
            fetch_trace = {
                "url": candidate.url,
                "final_url": canonical_url_value or candidate.url,
                "status_code": None,
                "content_type": content_type,
                "raw_size_bytes": len(candidate.raw_content.encode("utf-8")),
                "fetch_time_ms": 0,
                "cache_hit": False,
                "retry_count": 0,
                "timeout": False,
                "oversized_document": False,
                "max_size_bytes": None,
                "failure_reason": None,
                "fetch_channel": "raw_content",
                "error_type": None,
            }
            return parsed, content_type, fetched_at, None, None, fetch_trace

        fetch_result = self.fetcher.fetch(canonical_url_value or candidate.url)
        fetch_trace = self._fetch_result_trace(fetch_result)
        if fetch_result.error and not fetch_result.raw_text:
            return (
                ParsedDocument(title=None, clean_text="", content_type=None),
                fetch_result.content_type,
                fetch_result.fetched_at,
                fetch_result.raw_bytes_path,
                fetch_result.error,
                fetch_trace,
            )
        content_type = fetch_result.content_type or self._guess_content_type(candidate.url)
        try:
            if self._is_pdf(content_type) and fetch_result.raw_bytes_path:
                parsed = self.unified_parser.parse_file(fetch_result.raw_bytes_path, content_type=content_type)
            elif fetch_result.raw_bytes_path and self._is_structured_file(content_type, fetch_result.raw_bytes_path):
                parsed = self.unified_parser.parse_file(fetch_result.raw_bytes_path, content_type=content_type)
            else:
                parsed = self.unified_parser.parse_text(fetch_result.raw_text or "", content_type=content_type)
        except Exception as exc:
            return (
                ParsedDocument(title=None, clean_text="", content_type=content_type),
                content_type,
                fetch_result.fetched_at,
                fetch_result.raw_bytes_path,
                str(exc),
                fetch_trace,
            )
        return (
            parsed,
            content_type,
            fetch_result.fetched_at,
            fetch_result.raw_bytes_path,
            None,
            fetch_trace,
        )

    @staticmethod
    def _fetch_result_trace(fetch_result) -> dict:
        return {
            "url": fetch_result.url,
            "final_url": fetch_result.final_url,
            "status_code": fetch_result.status_code,
            "content_type": fetch_result.content_type,
            "raw_size_bytes": fetch_result.raw_size_bytes,
            "fetch_time_ms": fetch_result.fetch_time_ms,
            "cache_hit": fetch_result.cache_hit,
            "retry_count": fetch_result.retry_count,
            "timeout": fetch_result.timeout,
            "oversized_document": fetch_result.oversized_document,
            "max_size_bytes": fetch_result.max_size_bytes,
            "failure_reason": fetch_result.error,
            "fetch_channel": getattr(fetch_result, "fetch_channel", None),
            "error_type": getattr(fetch_result, "error_type", None),
        }

    @staticmethod
    def _should_parse_raw_content(candidate: SearchResultCandidate) -> bool:
        """Only trusted full-text payloads may bypass URL fetching.

        Search APIs often expose a `content` field that is just a snippet. Treating
        that as a fetched document produces one tiny chunk per result and makes
        run evidence look chunk-bound while not actually being full-text evidence.
        """

        metadata = candidate.metadata or {}
        if any(
            bool(metadata.get(key))
            for key in (
                "raw_content_is_fulltext",
                "content_is_fulltext",
                "fulltext",
                "is_fulltext",
            )
        ):
            return True
        provider = str(candidate.provider or "").lower()
        url = str(candidate.url or "").lower()
        if provider in {"workspace_text", "local_mock"}:
            return True
        return "mock.local" in url

    @staticmethod
    def _document_fetch_trace(document: DocumentRecord | None) -> dict:
        if document is None:
            return {}
        fetch_trace = document.metadata.get("fetch_trace")
        return fetch_trace if isinstance(fetch_trace, dict) else {}

    def _parse_text_payload(self, payload: str, content_type: str | None) -> ParsedDocument:
        if self._is_html(content_type):
            return self.html_parser.parse(payload, content_type=content_type)
        return ParsedDocument(
            title=None,
            clean_text=payload,
            content_type=content_type or "text/plain",
            metadata={"low_content": len(payload or "") < 500},
        )

    def _adapt_parsed_document(
        self,
        *,
        parsed: ParsedDocument,
        source_url: str | None,
    ) -> ParsedDocument:
        if self.parser_adapter is None or not parsed.blocks:
            return parsed
        parser_name = self._parser_name_for_parsed_document(parsed)
        adapted_blocks = self.parser_adapter.adapt(
            parsed.blocks,
            source_url=source_url,
            parser_name_override=parser_name,
        )
        parsed.blocks = adapted_blocks
        parsed.metadata["structured_blocks"] = [block.to_dict() for block in adapted_blocks]
        return parsed

    def _enhance_media_blocks(
        self,
        parsed: ParsedDocument,
        *,
        document_path: str | Path | None = None,
        content_type: str | None = None,
    ) -> ParsedDocument:
        if not self.enable_vlm_media_enhancement or not parsed.blocks:
            return parsed
        enhanced_blocks, trace = self.media_enhancer.enhance(
            parsed.blocks,
            document_path=document_path,
            content_type=content_type or parsed.content_type,
        )
        parsed.blocks = enhanced_blocks
        parsed.metadata["media_enhancement_trace"] = trace
        parsed.metadata["structured_blocks"] = [block.to_dict() for block in enhanced_blocks]
        return parsed

    @staticmethod
    def _parser_name_for_parsed_document(parsed: ParsedDocument) -> str:
        if parsed.parse_quality is not None and parsed.parse_quality.parser:
            return parsed.parse_quality.parser
        parse_quality = parsed.metadata.get("parse_quality")
        if isinstance(parse_quality, dict) and parse_quality.get("parser"):
            return str(parse_quality["parser"])
        return "parsed_document"

    @staticmethod
    def _build_toc_entries(
        *,
        parsed: ParsedDocument,
        blocks: list[DocumentBlock],
    ) -> list[dict]:
        existing_entries = parsed.metadata.get("toc_entries")
        normalized_existing: list[dict] = []
        if isinstance(existing_entries, list):
            for entry in existing_entries:
                if not isinstance(entry, dict):
                    continue
                title = " ".join(str(entry.get("title") or "").split()).strip()
                if not title:
                    continue
                section_path = entry.get("section_path")
                normalized_existing.append(
                    {
                        "title": title,
                        "level": int(entry.get("level") or (len(section_path) if isinstance(section_path, list) and section_path else 1)),
                        "page_num": entry.get("page_num"),
                        "section_path": list(section_path) if isinstance(section_path, list) and section_path else [title],
                    }
                )
        if normalized_existing:
            return normalized_existing

        derived_entries: list[dict] = []
        seen_paths: set[tuple[str, ...]] = set()
        for block in blocks:
            if block.block_type != BlockType.HEADING:
                continue
            path = tuple(block.section_path or [])
            if not path or path in seen_paths:
                continue
            seen_paths.add(path)
            derived_entries.append(
                {
                    "title": path[-1],
                    "level": int(block.metadata.get("heading_level") or len(path) or 1),
                    "page_num": block.page_num,
                    "section_path": list(path),
                }
            )
        return derived_entries

    @staticmethod
    def _link_toc_entries_to_chunks(
        *,
        toc_entries: list[dict],
        chunks: list[EvidenceChunkRecord],
    ) -> list[dict]:
        linked_entries: list[dict] = []
        for entry in toc_entries:
            path = tuple(entry.get("section_path") or [])
            title = str(entry.get("title") or "").strip()
            chunk_ids = [
                chunk.chunk_id
                for chunk in chunks
                if (
                    path
                    and tuple(chunk.metadata.get("section_path") or []) == path
                )
                or (
                    title
                    and str(chunk.section_title or "").strip() == title
                )
            ]
            linked_entries.append(
                {
                    **entry,
                    "chunk_ids": chunk_ids,
                }
            )
        return linked_entries

    def _write_clean_text(self, document_id: str, text: str) -> Path:
        path = self.clean_dir / f"{document_id}.txt"
        path.write_text(text, encoding="utf-8")
        return path

    @staticmethod
    def _document_id(url: str, content_hash: str) -> str:
        digest = hashlib.sha1(f"{url}|{content_hash}".encode()).hexdigest()[:16]
        return f"DOC_{digest}"

    @staticmethod
    def _domain(url: str | None) -> str | None:
        if not url:
            return None
        parsed = urlsplit(url)
        return parsed.netloc.lower() or None

    @staticmethod
    def _coerce_source_family(value: str | None) -> SourceFamily:
        normalized = (value or "unknown").strip()
        if normalized in VALID_SOURCE_FAMILIES:
            return normalized  # type: ignore[return-value]
        return "unknown"

    @staticmethod
    def _guess_content_type(url: str) -> str:
        return "application/pdf" if urlsplit(url).path.lower().endswith(".pdf") else "text/html"

    @staticmethod
    def _is_html(content_type: str | None) -> bool:
        normalized = (content_type or "").lower()
        return "html" in normalized or not normalized

    @staticmethod
    def _is_pdf(content_type: str | None) -> bool:
        return "pdf" in (content_type or "").lower()

    @staticmethod
    def _is_structured_file(content_type: str | None, raw_path: str | Path | None = None) -> bool:
        normalized = (content_type or "").lower()
        if any(
            token in normalized
            for token in (
                "wordprocessingml",
                "spreadsheet",
                "excel",
                "csv",
                "markdown",
            )
        ):
            return True
        suffix = Path(raw_path).suffix.lower() if raw_path else ""
        return suffix in {".docx", ".xlsx", ".xls", ".csv", ".md", ".markdown"}

    @staticmethod
    def _parser_version(content_type: str | None, *, parsed: ParsedDocument | None = None) -> str:
        if parsed is not None:
            parser_name = DocumentIngestionPipeline._parser_name_for_parsed_document(parsed)
            if parser_name and parser_name != "parsed_document":
                return parser_name
            pdf_trace = parsed.metadata.get("pdf_parse_trace")
            if isinstance(pdf_trace, dict) and pdf_trace.get("selected_parser"):
                return str(pdf_trace["selected_parser"])
        if DocumentIngestionPipeline._is_pdf(content_type):
            return PDFParser.parser_version
        if DocumentIngestionPipeline._is_html(content_type):
            return HTMLParser.parser_version
        return "text-plain-v1"

    @staticmethod
    def _source_constraint_score(metadata: dict) -> float:
        raw_score = metadata.get("source_constraint_score", 1.0)
        try:
            return float(raw_score)
        except (TypeError, ValueError):
            return 1.0

    @staticmethod
    def _metadata_warnings(
        *,
        parsed: ParsedDocument,
        fetch_trace: dict,
        source_constraint_violation: bool,
    ) -> list[str]:
        warnings: list[str] = []
        if parsed.metadata.get("low_content"):
            warnings.append("low_content")
        if fetch_trace.get("failure_reason"):
            warnings.append("fetch_failure")
        if fetch_trace.get("timeout"):
            warnings.append("fetch_timeout")
        if fetch_trace.get("oversized_document"):
            warnings.append("oversized_document")
        parse_quality = parsed.metadata.get("parse_quality")
        if isinstance(parse_quality, dict):
            warnings.extend(str(item) for item in parse_quality.get("warnings", []) or [])
        pdf_trace = parsed.metadata.get("pdf_parse_trace")
        if isinstance(pdf_trace, dict):
            if pdf_trace.get("likely_scanned"):
                warnings.append("likely_scanned_pdf")
            if pdf_trace.get("likely_two_column"):
                warnings.append("likely_two_column_pdf")
        if source_constraint_violation:
            warnings.append("source_constraint_violation")
        return sorted(set(warnings))

    @staticmethod
    def _citation_safe(
        *,
        candidate: SearchResultCandidate,
        parsed: ParsedDocument,
        fetch_trace: dict,
        source_family: str,
        source_constraint_score: float,
        metadata_warnings: list[str],
    ) -> bool:
        metadata_value = candidate.metadata.get("citation_safe")
        if isinstance(metadata_value, bool):
            return metadata_value
        if isinstance(metadata_value, str):
            return metadata_value.strip().lower() in {"1", "true", "yes", "y"}
        if source_family == "unknown":
            return False
        if parsed.metadata.get("low_content"):
            return False
        if fetch_trace.get("failure_reason") or fetch_trace.get("timeout"):
            return False
        if "source_constraint_violation" in metadata_warnings:
            return False
        return not (source_constraint_score and source_constraint_score < 0.35)

    @staticmethod
    def _source_quality_tier(
        *,
        candidate: SearchResultCandidate,
        source_family: str,
        citation_safe: bool,
    ) -> str:
        metadata_value = candidate.metadata.get("source_quality_tier")
        if metadata_value:
            return str(metadata_value).strip().lower()
        if not citation_safe:
            return "unsafe"
        if source_family in {"peer_reviewed_journal", "official_doc"}:
            return "high"
        if source_family in {"academic_preprint", "company_doc", "code", "web", "news", "local"}:
            return "medium"
        return "low"

    @staticmethod
    def _language(*metadata_dicts: dict) -> str | None:
        for metadata in metadata_dicts:
            value = metadata.get("language") or metadata.get("lang")
            if value:
                return str(value).strip().lower()
        return None

    @staticmethod
    def _classification_confidence(
        *,
        source_family: str,
        candidate_metadata: dict,
    ) -> float:
        value = candidate_metadata.get("classification_confidence")
        try:
            if value is not None:
                return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            pass
        return 0.35 if source_family == "unknown" else 0.7

    @staticmethod
    def _classification_reason(
        *,
        source_family: str,
        candidate: SearchResultCandidate,
    ) -> str:
        reason = candidate.metadata.get("classification_reason")
        if reason:
            return str(reason)
        return f"source_family_hint={candidate.source_family_hint or source_family}"
