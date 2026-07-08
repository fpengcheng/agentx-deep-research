"""Paragraph-aware text chunking for document-backed evidence."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum

from open_deep_research.evidence.document_models import EvidenceChunkRecord
from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock
from open_deep_research.ingestion.pdf_position_metadata import (
    build_pdf_position_fields,
    extract_pdf_positions,
    finalize_pdf_chunk_metadata,
)
from open_deep_research.ingestion.title_resolver import BODY_LEVEL, TitleResolver


@dataclass
class ChunkConfig:
    """Token-budget settings for full-text chunks."""

    target_tokens: int = 800
    overlap_tokens: int = 120
    min_tokens: int = 80
    max_tokens: int = 1100
    max_chars: int = 12000


class DocumentKind(StrEnum):
    """High-level document kind used by adaptive chunking."""

    ACADEMIC_PAPER = "academic_paper"
    OFFICIAL_REPORT = "official_report"
    HTML_ARTICLE = "html_article"
    API_DOC = "api_doc"
    NEWS = "news"
    BLOG = "blog"
    CODE_DOC = "code_doc"
    TABLE_HEAVY = "table_heavy"
    UNKNOWN = "unknown"


@dataclass
class AdaptiveChunkConfig:
    """Adaptive parent/child chunking settings."""

    child_target_tokens: int = 420
    child_min_tokens: int = 120
    child_max_tokens: int = 720
    child_max_chars: int = 12000
    parent_target_tokens: int = 1400
    parent_max_tokens: int = 2200
    overlap_sentences: int = 2
    max_overlap_ratio: float = 0.18
    preserve_tables: bool = True
    repeat_table_caption: bool = True
    repeat_section_header: bool = True
    enable_parent_child_chunks: bool = True
    enable_sentence_window_metadata: bool = True
    enable_table_aware_chunking: bool = True
    enable_media_context: bool = True
    enable_child_delimiter_split: bool = True
    enable_position_propagation: bool = True
    child_delimiters: tuple[str, ...] = ("\n\n", "\n- ", "\n* ")
    enable_reference_chunks: bool = False


@dataclass
class ChunkQuality:
    """Chunk quality metrics stored in chunk metadata."""

    size_compliance: float
    block_integrity: float
    section_coherence: float
    overlap_ratio: float
    duplicate_ratio: float
    table_integrity: float | None
    citation_density: float
    numeric_density: float
    low_content: bool

    def to_dict(self) -> dict:
        return {
            "size_compliance": self.size_compliance,
            "block_integrity": self.block_integrity,
            "section_coherence": self.section_coherence,
            "overlap_ratio": self.overlap_ratio,
            "duplicate_ratio": self.duplicate_ratio,
            "table_integrity": self.table_integrity,
            "citation_density": self.citation_density,
            "numeric_density": self.numeric_density,
            "low_content": self.low_content,
        }


@dataclass
class TextSpan:
    text: str
    char_start: int
    char_end: int
    section_title: str | None = None
    page_num: int | None = None
    metadata: dict | None = None


class TextChunker:
    """Split cleaned source text into stable, traceable evidence chunks."""

    def __init__(self, config: ChunkConfig | None = None) -> None:
        self.config = config or ChunkConfig()

    def chunk(
        self,
        *,
        document_id: str,
        text: str,
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        spans = self._split_oversized_spans(self._paragraph_spans(text or ""))
        if not spans:
            return []

        created_at = datetime.now(UTC).isoformat()
        chunks: list[EvidenceChunkRecord] = []
        current: list[TextSpan] = []
        current_tokens = 0

        for span in spans:
            span_tokens = self._count_tokens(span.text)
            current_chars = self._spans_char_count(current)
            if self._is_media_span(span):
                if current:
                    chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                    current = []
                    current_tokens = 0
                chunks.append(self._build_chunk(document_id, len(chunks), [span], created_at, metadata))
                continue
            should_flush = (
                current
                and (
                    current_tokens + span_tokens > self.config.target_tokens
                    or current_chars + len(span.text or "") > self.config.max_chars
                )
                and current_tokens >= self.config.min_tokens
            )
            if should_flush:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                current = self._overlap_tail(current)
                current_tokens = sum(self._count_tokens(item.text) for item in current)
            current.append(span)
            current_tokens += span_tokens

            if current_tokens >= self.config.max_tokens:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                current = self._overlap_tail(current)
                current_tokens = sum(self._count_tokens(item.text) for item in current)

        if current:
            if (
                chunks
                and current_tokens < self.config.min_tokens
                and not self._should_keep_separate_from_short_merge(
                    current=current,
                    previous=chunks[-1],
                    metadata=metadata,
                )
            ):
                previous = chunks.pop()
                merged = [
                    TextSpan(
                        text=previous.text,
                        char_start=previous.char_start or 0,
                        char_end=previous.char_end or 0,
                        section_title=previous.section_title,
                        page_num=previous.page_num,
                    ),
                    *current,
                ]
                chunks.append(self._build_chunk(document_id, len(chunks), merged, created_at, metadata))
            else:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
        return chunks

    @staticmethod
    def _is_media_span(span: TextSpan) -> bool:
        metadata = span.metadata or {}
        return bool(metadata.get("is_table") or metadata.get("is_image"))

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        """Split structured parser blocks into chunks while preserving block metadata."""

        spans = self._block_spans(blocks, document_id=document_id)
        if not spans:
            return []
        return self._pack_spans(
            document_id=document_id,
            spans=spans,
            metadata={**(metadata or {}), "chunk_input": "document_blocks"},
        )

    def _pack_spans(
        self,
        *,
        document_id: str,
        spans: list[TextSpan],
        metadata: dict | None,
    ) -> list[EvidenceChunkRecord]:
        spans = self._split_oversized_spans(spans)
        created_at = datetime.now(UTC).isoformat()
        chunks: list[EvidenceChunkRecord] = []
        current: list[TextSpan] = []
        current_tokens = 0

        for span in spans:
            span_tokens = self._count_tokens(span.text)
            current_chars = self._spans_char_count(current)
            if self._is_media_span(span) and metadata and metadata.get("preserve_media_chunks"):
                if current:
                    chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                    current = []
                    current_tokens = 0
                chunks.append(self._build_chunk(document_id, len(chunks), [span], created_at, metadata))
                continue
            current_section = self._section_path(current[-1]) if current else None
            next_section = self._section_path(span)
            section_changed = (
                current
                and current_section is not None
                and next_section is not None
                and current_section != next_section
            )
            if section_changed and current_tokens >= self.config.min_tokens:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                current = []
                current_tokens = 0
            should_flush = (
                current
                and (
                    current_tokens + span_tokens > self.config.target_tokens
                    or current_chars + len(span.text or "") > self.config.max_chars
                )
                and current_tokens >= self.config.min_tokens
            )
            if should_flush:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                current = self._overlap_tail(current)
                current_tokens = sum(self._count_tokens(item.text) for item in current)
            current.append(span)
            current_tokens += span_tokens

            if current_tokens >= self.config.max_tokens:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
                current = self._overlap_tail(current)
                current_tokens = sum(self._count_tokens(item.text) for item in current)

        if current:
            if (
                chunks
                and current_tokens < self.config.min_tokens
                and not self._should_keep_separate_from_short_merge(
                    current=current,
                    previous=chunks[-1],
                    metadata=metadata,
                )
            ):
                previous = chunks.pop()
                merged = [
                    TextSpan(
                        text=previous.text,
                        char_start=previous.char_start or 0,
                        char_end=previous.char_end or 0,
                        section_title=previous.section_title,
                        page_num=previous.page_num,
                        metadata=previous.metadata,
                    ),
                    *current,
                ]
                chunks.append(self._build_chunk(document_id, len(chunks), merged, created_at, metadata))
            else:
                chunks.append(self._build_chunk(document_id, len(chunks), current, created_at, metadata))
        return chunks

    def _split_oversized_spans(self, spans: list[TextSpan]) -> list[TextSpan]:
        resolved: list[TextSpan] = []
        for span in spans:
            if (
                self._count_tokens(span.text) <= self.config.max_tokens
                and len(span.text or "") <= self.config.max_chars
            ):
                resolved.append(span)
                continue
            resolved.extend(
                self._split_span_to_token_budget(
                    span,
                    self.config.max_tokens,
                    max_chars=self.config.max_chars,
                )
            )
        return resolved

    def _split_span_to_token_budget(
        self,
        span: TextSpan,
        max_tokens: int,
        *,
        max_chars: int | None = None,
    ) -> list[TextSpan]:
        if max_tokens <= 0:
            return [span]
        parts: list[str] = []
        current: list[str] = []
        current_tokens = 0
        max_chars = max_chars or self.config.max_chars
        lines = [line.strip() for line in (span.text or "").splitlines() if line.strip()]
        if not lines:
            lines = [span.text]
        for line in lines:
            line_tokens = self._count_tokens(line)
            if line_tokens > max_tokens or len(line) > max_chars:
                if current:
                    parts.append("\n".join(current).strip())
                    current = []
                    current_tokens = 0
                token_parts = re.findall(r"\w+|[^\w\s]", line, flags=re.UNICODE)
                if not token_parts:
                    token_parts = [line]
                piece: list[str] = []
                piece_tokens = 0
                for token in token_parts:
                    if len(token) > max_chars:
                        if piece:
                            parts.append(" ".join(piece).strip())
                            piece = []
                            piece_tokens = 0
                        parts.extend(self._split_text_by_chars(token, max_chars))
                        continue
                    candidate = " ".join([*piece, token]).strip()
                    if piece and (piece_tokens + 1 > max_tokens or len(candidate) > max_chars):
                        parts.append(" ".join(piece).strip())
                        piece = []
                        piece_tokens = 0
                    piece.append(token)
                    piece_tokens += 1
                if piece:
                    parts.append(" ".join(piece).strip())
                continue
            current_text = "\n".join([*current, line]).strip()
            if current and (
                current_tokens + line_tokens > max_tokens
                or len(current_text) > max_chars
            ):
                parts.append("\n".join(current).strip())
                current = []
                current_tokens = 0
            current.append(line)
            current_tokens += line_tokens
        if current:
            parts.append("\n".join(current).strip())

        output: list[TextSpan] = []
        cursor = span.char_start
        bounded_parts: list[str] = []
        for part in (part for part in parts if part):
            if len(part) <= max_chars:
                bounded_parts.append(part)
            else:
                bounded_parts.extend(self._split_text_by_chars(part, max_chars))
        for index, part in enumerate(part for part in bounded_parts if part):
            metadata = {
                **(span.metadata or {}),
                "oversized_split_part_index": index,
                "oversized_split_part_count": len(bounded_parts),
            }
            if self._is_media_span(span):
                metadata["media_split_part_index"] = index
                metadata["media_split_part_count"] = len(bounded_parts)
                if metadata.get("is_table"):
                    metadata["table_part_index"] = index
                    metadata["table_part_count"] = len(bounded_parts)
                    row_range = self._table_part_row_range(
                        metadata=metadata,
                        part_text=part,
                        part_index=index,
                        part_count=len(bounded_parts),
                    )
                    if row_range is not None:
                        metadata["table.row_range"] = row_range
                        metadata["row_range"] = row_range
                        metadata["table_part_row_range"] = row_range
            char_start = cursor
            char_end = char_start + len(part)
            cursor = char_end
            output.append(
                TextSpan(
                    text=part,
                    char_start=char_start,
                    char_end=char_end,
                    section_title=span.section_title,
                    page_num=span.page_num,
                    metadata=metadata,
                )
            )
        return output or [span]

    @staticmethod
    def _table_part_row_range(
        *,
        metadata: dict,
        part_text: str,
        part_index: int,
        part_count: int,
    ) -> list[int] | None:
        if part_count <= 1:
            existing = metadata.get("row_range") or metadata.get("table.row_range")
            return existing if isinstance(existing, list) and len(existing) == 2 else None
        rows = metadata.get("table.rows")
        if not isinstance(rows, list) or not rows:
            existing = metadata.get("row_range") or metadata.get("table.row_range")
            return existing if isinstance(existing, list) and len(existing) == 2 else None
        matched_indexes = TextChunker._matching_table_row_indexes(
            rows=rows,
            part_text=part_text,
        )
        if matched_indexes:
            return [min(matched_indexes), max(matched_indexes)]
        start = int(part_index * len(rows) / part_count)
        end = int((part_index + 1) * len(rows) / part_count) - 1
        end = max(start, min(end, len(rows) - 1))
        return [start, end]

    @staticmethod
    def _matching_table_row_indexes(
        *,
        rows: list,
        part_text: str,
    ) -> list[int]:
        normalized_part = TextChunker._normalize_table_match_text(part_text)
        if not normalized_part:
            return []
        indexes: list[int] = []
        for index, row in enumerate(rows):
            if not isinstance(row, list):
                continue
            cells = [
                TextChunker._normalize_table_match_text(str(cell or ""))
                for cell in row
                if str(cell or "").strip()
            ]
            if not cells:
                continue
            row_text = TextChunker._normalize_table_match_text(" ".join(cells))
            if row_text and row_text in normalized_part:
                indexes.append(index)
                continue
            distinctive_cells = [cell for cell in cells if len(cell) >= 3]
            if distinctive_cells and all(cell in normalized_part for cell in distinctive_cells[:3]):
                indexes.append(index)
        return indexes

    @staticmethod
    def _normalize_table_match_text(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip().lower()

    @staticmethod
    def _split_text_by_chars(text: str, max_chars: int) -> list[str]:
        if max_chars <= 0 or len(text) <= max_chars:
            return [text]
        return [
            text[start : start + max_chars].strip()
            for start in range(0, len(text), max_chars)
            if text[start : start + max_chars].strip()
        ]

    def _should_keep_separate_from_short_merge(
        self,
        *,
        current: list[TextSpan],
        previous: EvidenceChunkRecord,
        metadata: dict | None,
    ) -> bool:
        if not metadata or not metadata.get("preserve_media_chunks"):
            return False
        if any(self._is_media_span(span) for span in current):
            return True
        previous_metadata = previous.metadata or {}
        return bool(
            int(previous_metadata.get("table_count") or 0) > 0
            or int(previous_metadata.get("image_count") or 0) > 0
            or previous_metadata.get("media_refs")
            or previous_metadata.get("media_artifact_paths")
        )

    @staticmethod
    def _section_path(span: TextSpan) -> tuple[str, ...] | None:
        metadata = span.metadata or {}
        section_path = metadata.get("section_path")
        if isinstance(section_path, list) and section_path:
            return tuple(str(item) for item in section_path)
        if span.section_title:
            return (span.section_title,)
        return None

    def _paragraph_spans(self, text: str) -> list[TextSpan]:
        spans: list[TextSpan] = []
        current_section: str | None = None
        current_page: int | None = None
        for match in re.finditer(r"\S(?:.*?)(?=\n\s*\n|\Z)", text, flags=re.DOTALL):
            raw = match.group(0).strip()
            if not raw:
                continue
            page_match = re.match(r"^\[PAGE\s+(\d+)\]\s*(.*)$", raw, flags=re.DOTALL)
            if page_match:
                current_page = int(page_match.group(1))
                raw = page_match.group(2).strip()
                if not raw:
                    continue
            if self._is_heading(raw):
                current_section = raw.lstrip("# ").strip()
                continue
            spans.append(
                TextSpan(
                    text=raw,
                    char_start=match.start(),
                    char_end=match.end(),
                    section_title=current_section,
                    page_num=current_page,
                    metadata={},
                )
            )
        return spans

    def _block_spans(
        self,
        blocks: list[DocumentBlock],
        *,
        document_id: str,
    ) -> list[TextSpan]:
        spans: list[TextSpan] = []
        for block in blocks:
            text = self._block_retrieval_text(block)
            if not text:
                continue
            section_title = block.section_path[-1] if block.section_path else None
            block_metadata = block.to_chunk_metadata()
            if block.block_type == BlockType.TABLE:
                block_metadata = self._with_table_group_metadata(
                    block=block,
                    document_id=document_id,
                    metadata=block_metadata,
                )
            spans.append(
                TextSpan(
                    text=text,
                    char_start=block.char_start or 0,
                    char_end=block.char_end or 0,
                    section_title=section_title,
                    page_num=block.page_num,
                    metadata={
                        "block_id": block.block_id,
                        "block_type": block.block_type.value,
                        "section_path": block.section_path,
                        "is_table": block.block_type == BlockType.TABLE,
                        "is_image": block.block_type == BlockType.IMAGE,
                        "is_equation": block.block_type == BlockType.EQUATION,
                        **block_metadata,
                    },
                )
            )
        return spans

    @staticmethod
    def _with_table_group_metadata(
        *,
        block: DocumentBlock,
        document_id: str,
        metadata: dict,
    ) -> dict:
        table = block.table
        existing_table_id = (
            metadata.get("table_id")
            or metadata.get("table.id")
            or metadata.get("table.group_id")
        )
        if existing_table_id:
            table_id = str(existing_table_id)
        else:
            table_key = "|".join(
                [
                    document_id,
                    block.block_id,
                    str(block.page_num or ""),
                    str(metadata.get("caption.text") or metadata.get("table.caption") or ""),
                ]
            )
            table_id = f"{document_id}_T{hashlib.sha1(table_key.encode()).hexdigest()[:10]}"

        rows = list(table.rows or []) if table else []
        columns = list(table.columns or []) if table else []
        row_range = metadata.get("row_range") or metadata.get("table.row_range")
        if row_range is None and rows:
            row_range = [0, len(rows) - 1]

        resolved = {
            **metadata,
            "table_id": table_id,
            "table.id": table_id,
            "table.group_id": table_id,
            "table.full_row_count": len(rows),
            "table.full_column_count": len(columns),
        }
        if rows and "table.rows" not in resolved:
            resolved["table.rows"] = rows
        if columns and "table.columns" not in resolved:
            resolved["table.columns"] = columns
        if row_range is not None:
            resolved["table.row_range"] = row_range
            resolved["row_range"] = row_range
        return resolved

    def _overlap_tail(self, spans: list[TextSpan]) -> list[TextSpan]:
        if not spans or self.config.overlap_tokens <= 0:
            return []
        selected: list[TextSpan] = []
        tokens = 0
        for span in reversed(spans):
            span_tokens = self._count_tokens(span.text)
            if selected and tokens + span_tokens > self.config.overlap_tokens:
                break
            selected.append(span)
            tokens += span_tokens
        return list(reversed(selected))

    @staticmethod
    def _spans_char_count(spans: list[TextSpan]) -> int:
        if not spans:
            return 0
        return sum(len(span.text or "") for span in spans) + max(0, len(spans) - 1) * 2

    def _build_chunk(
        self,
        document_id: str,
        index: int,
        spans: list[TextSpan],
        created_at: str,
        metadata: dict | None,
    ) -> EvidenceChunkRecord:
        text = "\n\n".join(span.text for span in spans).strip()
        truncated_to_max_chars = False
        original_char_count = len(text)
        if self.config.max_chars > 0 and len(text) > self.config.max_chars:
            clipped = text[: self.config.max_chars].rsplit(" ", 1)[0].strip()
            text = clipped or text[: self.config.max_chars].strip()
            truncated_to_max_chars = True
        chunk_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        page_nums = [span.page_num for span in spans if span.page_num is not None]
        section_title = next((span.section_title for span in spans if span.section_title), None)
        chunk_metadata = {
            "chunk_index": index,
            "source_metadata": metadata or {},
        }
        span_metadata = [span.metadata or {} for span in spans if span.metadata]
        if span_metadata:
            block_ids = [
                item["block_id"]
                for item in span_metadata
                if item.get("block_id")
            ]
            block_types = [
                item["block_type"]
                for item in span_metadata
                if item.get("block_type")
            ]
            section_paths = [
                item["section_path"]
                for item in span_metadata
                if item.get("section_path")
            ]
            positions = [
                position
                for item in span_metadata
                for position in extract_pdf_positions(item)
            ]
            context_above = [
                str(item.get("context_above") or "").strip()
                for item in span_metadata
                if item.get("context_above")
            ]
            context_below = [
                str(item.get("context_below") or "").strip()
                for item in span_metadata
                if item.get("context_below")
            ]
            media_refs = [
                str(item.get("media.ref") or item.get("image_ref") or "").strip()
                for item in span_metadata
                if item.get("media.ref") or item.get("image_ref")
            ]
            media_paths = [
                str(item.get("media.artifact_path") or item.get("image_path") or "").strip()
                for item in span_metadata
                if item.get("media.artifact_path") or item.get("image_path")
            ]
            media_descriptions = [
                str(item.get("media.description") or item.get("image_description") or "").strip()
                for item in span_metadata
                if item.get("media.description") or item.get("image_description")
            ]
            media_enhancement_providers = [
                str(item.get("media_enhancement_provider") or "").strip()
                for item in span_metadata
                if item.get("media_enhancement_provider")
            ]
            media_enhancement_models = [
                str(item.get("media_enhancement_model") or "").strip()
                for item in span_metadata
                if item.get("media_enhancement_model")
            ]
            media_prompt_profiles = self._unique_string_values(
                span_metadata,
                "media.prompt_profile",
                "media_enhancement_prompt_profile",
            )
            visual_kinds = self._unique_string_values(
                span_metadata,
                "media.visual_kind",
            )
            visual_payloads = [
                payload
                for item in span_metadata
                for payload in [item.get("media.visual_payload")]
                if isinstance(payload, dict)
            ]
            visible_text = self._flatten_string_values(span_metadata, "media.visible_text")
            visual_data_points = self._flatten_string_values(span_metadata, "media.data_points")
            visual_axes_labels = self._flatten_string_values(span_metadata, "media.axes_labels")
            visual_legend_labels = self._flatten_string_values(span_metadata, "media.legend_labels")
            visual_units = self._flatten_string_values(span_metadata, "media.units")
            visual_unclear_regions = self._flatten_string_values(span_metadata, "media.unclear_regions")
            visual_confidences = self._unique_string_values(span_metadata, "media.visual_confidence")
            caption_texts = self._unique_string_values(span_metadata, "caption.text", "table.caption")
            caption_relations = self._unique_string_values(span_metadata, "caption.relation")
            table_sources = self._unique_string_values(span_metadata, "table.source")
            table_ids = self._unique_string_values(
                span_metadata,
                "table_id",
                "table.id",
                "table.group_id",
            )
            table_full_row_counts = [
                item.get("table.full_row_count")
                for item in span_metadata
                if item.get("table.full_row_count") is not None
            ]
            table_full_column_counts = [
                item.get("table.full_column_count")
                for item in span_metadata
                if item.get("table.full_column_count") is not None
            ]
            table_rows = [
                rows
                for item in span_metadata
                for rows in [item.get("table.rows")]
                if isinstance(rows, list) and rows
            ]
            table_columns = [
                columns
                for item in span_metadata
                for columns in [item.get("table.columns")]
                if isinstance(columns, list) and columns
            ]
            normalization_warnings = self._flatten_string_values(span_metadata, "normalization.warnings")
            normalization_qualities = [
                quality
                for item in span_metadata
                for quality in [item.get("normalization.quality")]
                if isinstance(quality, dict)
            ]
            media_split_part_indexes = [
                item.get("media_split_part_index")
                for item in span_metadata
                if item.get("media_split_part_index") is not None
            ]
            media_split_part_counts = [
                item.get("media_split_part_count")
                for item in span_metadata
                if item.get("media_split_part_count") is not None
            ]
            table_part_indexes = [
                item.get("table_part_index")
                for item in span_metadata
                if item.get("table_part_index") is not None
            ]
            table_part_counts = [
                item.get("table_part_count")
                for item in span_metadata
                if item.get("table_part_count") is not None
            ]
            row_ranges = [
                item.get("row_range") or item.get("table.row_range")
                for item in span_metadata
                if item.get("row_range") or item.get("table.row_range")
            ]
            col_ranges = [
                item.get("col_range") or item.get("table.col_range")
                for item in span_metadata
                if item.get("col_range") or item.get("table.col_range")
            ]
            chunk_metadata.update(
                {
                    "block_ids": block_ids,
                    "block_types": block_types,
                    "section_path": section_paths[-1] if section_paths else [],
                    "table_count": sum(1 for item in span_metadata if item.get("is_table")),
                    "image_count": sum(1 for item in span_metadata if item.get("is_image")),
                    "equation_count": sum(1 for item in span_metadata if item.get("is_equation")),
                    "block_integrity": 1.0,
                }
            )
            if positions:
                chunk_metadata.update(build_pdf_position_fields(positions))
            if context_above:
                chunk_metadata["context_above"] = "\n".join(context_above)
            if context_below:
                chunk_metadata["context_below"] = "\n".join(context_below)
            if media_refs:
                chunk_metadata["media_refs"] = media_refs
            if media_paths:
                chunk_metadata["media_artifact_paths"] = media_paths
            if media_descriptions:
                chunk_metadata["media_descriptions"] = media_descriptions
            if media_enhancement_providers:
                chunk_metadata["media_enhancement_providers"] = sorted(
                    set(media_enhancement_providers)
                )
            if media_enhancement_models:
                chunk_metadata["media_enhancement_models"] = sorted(
                    set(media_enhancement_models)
                )
            if media_prompt_profiles:
                chunk_metadata["media_prompt_profiles"] = media_prompt_profiles
            if visual_kinds:
                chunk_metadata["has_visual"] = True
                chunk_metadata["visual_kinds"] = visual_kinds
            if visual_payloads:
                chunk_metadata["visual_payloads"] = visual_payloads
            if visible_text:
                chunk_metadata["visible_text"] = visible_text
            if visual_data_points:
                chunk_metadata["visual_data_points"] = visual_data_points
            if visual_axes_labels:
                chunk_metadata["visual_axes_labels"] = visual_axes_labels
            if visual_legend_labels:
                chunk_metadata["visual_legend_labels"] = visual_legend_labels
            if visual_units:
                chunk_metadata["visual_units"] = visual_units
            if visual_unclear_regions:
                chunk_metadata["visual_unclear_regions"] = visual_unclear_regions
            if visual_confidences:
                chunk_metadata["visual_confidences"] = visual_confidences
            if caption_texts:
                chunk_metadata["caption_texts"] = caption_texts
            if caption_relations:
                chunk_metadata["caption_relations"] = caption_relations
            if table_sources:
                chunk_metadata["table_sources"] = table_sources
            if table_ids:
                chunk_metadata["table_ids"] = table_ids
                if len(table_ids) == 1:
                    chunk_metadata["table_id"] = table_ids[0]
            if table_full_row_counts:
                chunk_metadata["table_full_row_count"] = table_full_row_counts[0]
            if table_full_column_counts:
                chunk_metadata["table_full_column_count"] = table_full_column_counts[0]
            if table_rows:
                chunk_metadata["table_rows"] = table_rows
            if table_columns:
                chunk_metadata["table_columns"] = table_columns
            if normalization_warnings:
                chunk_metadata["normalization_warnings"] = normalization_warnings
            if normalization_qualities:
                chunk_metadata["normalization_qualities"] = normalization_qualities
            if media_split_part_indexes:
                chunk_metadata["media_split_part_index"] = media_split_part_indexes[0]
            if media_split_part_counts:
                chunk_metadata["media_split_part_count"] = media_split_part_counts[0]
            if table_part_indexes:
                chunk_metadata["table_part_index"] = table_part_indexes[0]
            elif media_split_part_indexes and table_ids:
                chunk_metadata["table_part_index"] = media_split_part_indexes[0]
            if table_part_counts:
                chunk_metadata["table_part_count"] = table_part_counts[0]
            elif media_split_part_counts and table_ids:
                chunk_metadata["table_part_count"] = media_split_part_counts[0]
            if row_ranges:
                chunk_metadata["row_ranges"] = row_ranges
                if len(row_ranges) == 1:
                    chunk_metadata["row_range"] = row_ranges[0]
                    if table_ids:
                        chunk_metadata["table_row_range"] = row_ranges[0]
            if col_ranges:
                chunk_metadata["col_ranges"] = col_ranges
                if len(col_ranges) == 1:
                    chunk_metadata["col_range"] = col_ranges[0]
        if page_nums:
            chunk_metadata["page_range"] = [min(page_nums), max(page_nums)]
        if truncated_to_max_chars:
            chunk_metadata["truncated_to_max_chars"] = True
            chunk_metadata["original_char_count"] = original_char_count
            chunk_metadata["max_chars"] = self.config.max_chars
        chunk_metadata = finalize_pdf_chunk_metadata(chunk_metadata)
        return EvidenceChunkRecord(
            chunk_id=f"{document_id}_C{index:04d}_{chunk_hash[:10]}",
            document_id=document_id,
            text=text,
            section_title=section_title,
            page_num=page_nums[0] if page_nums else None,
            char_start=spans[0].char_start,
            char_end=spans[-1].char_end,
            token_count=self._count_tokens(text),
            chunk_hash=chunk_hash,
            created_at=created_at,
            metadata=chunk_metadata,
        )

    @staticmethod
    def _block_retrieval_text(block: DocumentBlock) -> str:
        text = (block.text or "").strip()
        description = (block.image_description or "").strip()
        if (
            description
            and block.block_type in {BlockType.TABLE, BlockType.IMAGE, BlockType.EQUATION}
            and description not in text
        ):
            return "\n\n".join(part for part in [text, f"Visual description: {description}"] if part)
        return text

    @staticmethod
    def _unique_string_values(items: list[dict], *keys: str) -> list[str]:
        values: list[str] = []
        seen: set[str] = set()
        for item in items:
            for key in keys:
                value = item.get(key)
                candidates = value if isinstance(value, list) else [value]
                for candidate in candidates:
                    text = str(candidate or "").strip()
                    if text and text not in seen:
                        seen.add(text)
                        values.append(text)
        return values

    @staticmethod
    def _flatten_string_values(items: list[dict], key: str) -> list[str]:
        values: list[str] = []
        seen: set[str] = set()
        for item in items:
            raw = item.get(key)
            if isinstance(raw, list):
                candidates = raw
            elif raw:
                candidates = [raw]
            else:
                candidates = []
            for candidate in candidates:
                text = str(candidate or "").strip()
                if text and text not in seen:
                    seen.add(text)
                    values.append(text)
        return values

    @staticmethod
    def _count_tokens(text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text or "", flags=re.UNICODE))

    @staticmethod
    def _is_heading(text: str) -> bool:
        stripped = text.strip()
        if stripped.startswith("#") and len(stripped) <= 160:
            return True
        return "\n" not in stripped and len(stripped) <= 90 and stripped.endswith(":")


class AdaptiveEvidenceChunker:
    """Section-aware parent/child chunker for document-backed RAG evidence."""

    def __init__(self, config: AdaptiveChunkConfig | None = None) -> None:
        self.config = config or AdaptiveChunkConfig()
        self.title_resolver = TitleResolver()

    def chunk(
        self,
        *,
        document_id: str,
        text: str,
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        fallback_config = ChunkConfig(
            target_tokens=self.config.child_target_tokens,
            min_tokens=self.config.child_min_tokens,
            max_tokens=self.config.child_max_tokens,
            max_chars=self.config.child_max_chars,
            overlap_tokens=0,
        )
        chunks = TextChunker(fallback_config).chunk(
            document_id=document_id,
            text=text,
            metadata={**(metadata or {}), "chunk_input": "plain_text"},
        )
        return self._finalize_children(
            document_id=document_id,
            children=chunks,
            document_kind=self._document_kind(metadata),
            include_parents=False,
        )

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        prepared_blocks = self._prepare_blocks(blocks)
        indexable_blocks = [
            block
            for block in prepared_blocks
            if block.metadata.get("should_index", True)
            and (self.config.enable_reference_chunks or block.block_type != BlockType.REFERENCE)
        ]
        child_config = ChunkConfig(
            target_tokens=self.config.child_target_tokens,
            min_tokens=self.config.child_min_tokens,
            max_tokens=self.config.child_max_tokens,
            max_chars=self.config.child_max_chars,
            overlap_tokens=0,
        )
        children = TextChunker(child_config).chunk_blocks(
            document_id=document_id,
            blocks=indexable_blocks,
            metadata={
                **(metadata or {}),
                "chunk_input": "document_blocks",
                "preserve_media_chunks": self.config.enable_table_aware_chunking,
            },
        )
        document_kind = self._document_kind(metadata)
        finalized_children = self._finalize_children(
            document_id=document_id,
            children=children,
            document_kind=document_kind,
            include_parents=self.config.enable_parent_child_chunks,
        )
        if not self.config.enable_parent_child_chunks:
            return finalized_children
        parents = self._build_parent_chunks(
            document_id=document_id,
            children=finalized_children,
            document_kind=document_kind,
        )
        parent_by_section = {
            tuple(parent.metadata.get("section_path") or []): parent.chunk_id
            for parent in parents
        }
        for child in finalized_children:
            section_key = tuple(child.metadata.get("section_path") or [])
            parent_id = parent_by_section.get(section_key)
            if parent_id:
                child.metadata["parent_chunk_id"] = parent_id
        return [*parents, *finalized_children]

    def _prepare_blocks(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        prepared = self._infer_section_paths(blocks)
        if self.config.enable_media_context:
            prepared = self._attach_media_context(prepared)
        if self.config.enable_child_delimiter_split:
            prepared = self._split_blocks_by_child_delimiters(prepared)
        return prepared

    def _infer_section_paths(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        current_path: list[str] = []
        resolved: list[DocumentBlock] = []
        title_levels = self.title_resolver.resolve(blocks)
        for block in blocks:
            text = (block.text or "").strip()
            if not text:
                resolved.append(block)
                continue
            if block.section_path:
                current_path = list(block.section_path)
                resolved.append(block)
                continue
            resolution = title_levels.get(block.block_id)
            if resolution and resolution.is_title:
                level = resolution.level
                current_path = current_path[: max(0, level - 1)]
                current_path.append(resolution.normalized_title or self._normalize_heading_text(text))
                metadata = {
                    **block.metadata,
                    "title_level": level,
                    "title_resolution_source": resolution.source,
                }
                resolved.append(replace(block, section_path=list(current_path), metadata=metadata))
                continue
            if current_path:
                resolved.append(replace(block, section_path=list(current_path)))
            else:
                resolved.append(block)
        return resolved

    def _attach_media_context(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        resolved: list[DocumentBlock] = []
        for index, block in enumerate(blocks):
            if block.block_type not in {BlockType.TABLE, BlockType.IMAGE}:
                resolved.append(block)
                continue
            context_above = self._neighbor_text(blocks, index, reverse=True)
            context_below = self._neighbor_text(blocks, index, reverse=False)
            text_parts = [context_above, block.text, context_below]
            metadata = {
                **block.metadata,
                "context_above": context_above,
                "context_below": context_below,
                "media_context_attached": bool(context_above or context_below),
            }
            resolved.append(
                replace(
                    block,
                    text="\n\n".join(part for part in text_parts if part).strip(),
                    metadata=metadata,
                )
            )
        return resolved

    def _neighbor_text(
        self,
        blocks: list[DocumentBlock],
        index: int,
        *,
        reverse: bool,
    ) -> str:
        selected: list[str] = []
        token_count = 0
        cursor = index - 1 if reverse else index + 1
        step = -1 if reverse else 1
        while 0 <= cursor < len(blocks) and token_count < 120:
            neighbor = blocks[cursor]
            cursor += step
            if neighbor.block_type in {BlockType.TABLE, BlockType.IMAGE}:
                continue
            text = (neighbor.text or "").strip()
            if not text:
                continue
            window = self._sentence_window(text, tail=reverse) or text
            selected.append(window)
            token_count += TextChunker._count_tokens(window)
            if token_count >= 120:
                break
        if reverse:
            selected.reverse()
        return " ".join(selected).strip()

    def _split_blocks_by_child_delimiters(self, blocks: list[DocumentBlock]) -> list[DocumentBlock]:
        split_blocks: list[DocumentBlock] = []
        for block in blocks:
            if block.block_type in {BlockType.TABLE, BlockType.IMAGE}:
                split_blocks.append(block)
                continue
            if TextChunker._count_tokens(block.text) <= self.config.child_max_tokens:
                split_blocks.append(block)
                continue
            parts = self._split_text_by_delimiters(block.text)
            if len(parts) <= 1:
                split_blocks.append(block)
                continue
            cursor = block.char_start or 0
            for part_index, part in enumerate(parts):
                char_start = cursor
                char_end = char_start + len(part)
                cursor = char_end
                metadata = {
                    **block.metadata,
                    "split_from_block_id": block.block_id,
                    "split_part_index": part_index,
                    "split_part_count": len(parts),
                }
                split_blocks.append(
                    replace(
                        block,
                        block_id=f"{block.block_id}_S{part_index:03d}",
                        text=part,
                        char_start=char_start,
                        char_end=char_end,
                        metadata=metadata,
                    )
                )
        return split_blocks

    def _split_text_by_delimiters(self, text: str) -> list[str]:
        parts = [text.strip()]
        for delimiter in self.config.child_delimiters:
            next_parts: list[str] = []
            for part in parts:
                if TextChunker._count_tokens(part) <= self.config.child_max_tokens:
                    next_parts.append(part)
                    continue
                next_parts.extend(piece.strip() for piece in part.split(delimiter) if piece.strip())
            parts = next_parts
        return parts

    @staticmethod
    def _is_title_like_block(block: DocumentBlock) -> bool:
        text = (block.text or "").strip()
        if not text:
            return False
        resolution = TitleResolver().resolve([block]).get(block.block_id)
        if resolution and resolution.level < BODY_LEVEL:
            return True
        if block.block_type in {BlockType.TITLE, BlockType.HEADING, BlockType.ABSTRACT}:
            return True
        if text.startswith("#"):
            return True
        if re.match(r"^(?:\d+\.)+\s+\S", text):
            return True
        if re.match(r"^第[一二三四五六七八九十\d]+[章节部分]\s*\S*", text):
            return True
        return "\n" not in text and len(text) <= 100 and text.endswith(":")

    @staticmethod
    def _heading_level(block: DocumentBlock) -> int:
        text = (block.text or "").strip()
        if block.section_path:
            return len(block.section_path)
        if text.startswith("#"):
            return min(len(text) - len(text.lstrip("#")), 6)
        numbered = re.match(r"^((?:\d+\.)+)\s+\S", text)
        if numbered:
            return min(numbered.group(1).count(".") + 1, 6)
        return 1

    @staticmethod
    def _normalize_heading_text(text: str) -> str:
        return text.lstrip("#").strip() or text.strip()

    def _finalize_children(
        self,
        *,
        document_id: str,
        children: list[EvidenceChunkRecord],
        document_kind: DocumentKind,
        include_parents: bool,
    ) -> list[EvidenceChunkRecord]:
        del document_id, include_parents
        for index, chunk in enumerate(children):
            previous_chunk = children[index - 1] if index > 0 else None
            next_chunk = children[index + 1] if index + 1 < len(children) else None
            quality = self._chunk_quality(chunk)
            if not self.config.enable_position_propagation:
                self._strip_position_metadata(chunk.metadata)
            chunk.metadata.update(
                {
                    "chunk_strategy": "adaptive_section_parent_child_v1",
                    "document_kind": document_kind.value,
                    "chunk_level": "child",
                    "retrieval_role": "claim_evidence",
                    "quality": quality.to_dict(),
                }
            )
            if self.config.enable_sentence_window_metadata:
                chunk.metadata.update(
                    {
                        "prev_sentence_window": self._sentence_window(
                            previous_chunk.text if previous_chunk else "",
                            tail=True,
                        ),
                        "next_sentence_window": self._sentence_window(
                            next_chunk.text if next_chunk else "",
                            tail=False,
                        ),
                        "prev_chunk_id": previous_chunk.chunk_id if previous_chunk else None,
                        "next_chunk_id": next_chunk.chunk_id if next_chunk else None,
                    }
                )
        return children

    def _build_parent_chunks(
        self,
        *,
        document_id: str,
        children: list[EvidenceChunkRecord],
        document_kind: DocumentKind,
    ) -> list[EvidenceChunkRecord]:
        grouped: dict[tuple, list[EvidenceChunkRecord]] = {}
        for child in children:
            section_key = tuple(child.metadata.get("section_path") or [])
            grouped.setdefault(section_key, []).append(child)

        created_at = datetime.now(UTC).isoformat()
        parents: list[EvidenceChunkRecord] = []
        for index, (section_key, section_children) in enumerate(grouped.items()):
            text = "\n\n".join(child.text for child in section_children).strip()
            if not text:
                continue
            if TextChunker._count_tokens(text) > self.config.parent_max_tokens:
                text = self._truncate_text_to_token_budget(text, self.config.parent_max_tokens)
            chunk_hash = hashlib.sha256(text.encode()).hexdigest()
            page_nums = [
                page
                for child in section_children
                for page in [child.page_num]
                if page is not None
            ]
            positions = [
                position
                for child in section_children
                for position in extract_pdf_positions(child.metadata)
            ]
            table_ids = sorted(
                {
                    str(table_id)
                    for child in section_children
                    for table_id in (
                        child.metadata.get("table_ids")
                        if isinstance(child.metadata.get("table_ids"), list)
                        else [child.metadata.get("table_id")]
                    )
                    if table_id
                }
            )
            position_fields = (
                build_pdf_position_fields(positions)
                if self.config.enable_position_propagation
                else {}
            )
            parent = EvidenceChunkRecord(
                chunk_id=f"{document_id}_P{index:04d}_{chunk_hash[:10]}",
                document_id=document_id,
                text=text,
                section_title=section_key[-1] if section_key else None,
                page_num=min(page_nums) if page_nums else None,
                char_start=section_children[0].char_start,
                char_end=section_children[-1].char_end,
                token_count=TextChunker._count_tokens(text),
                chunk_hash=chunk_hash,
                created_at=created_at,
                metadata={
                    "chunk_strategy": "adaptive_section_parent_child_v1",
                    "document_kind": document_kind.value,
                    "chunk_level": "parent",
                    "retrieval_role": "section_overview",
                    "child_chunk_ids": [child.chunk_id for child in section_children],
                    "section_path": list(section_key),
                    "page_range": (
                        [min(page_nums), max(page_nums)]
                        if self.config.enable_position_propagation and page_nums
                        else None
                    ),
                    "should_cite": False,
                    "quality": self._chunk_quality(section_children[0]).to_dict(),
                    "table_ids": table_ids,
                    "table_count": len(table_ids),
                    **position_fields,
                },
            )
            if not self.config.enable_position_propagation:
                self._strip_position_metadata(parent.metadata)
            parents.append(parent)
        return parents

    @staticmethod
    def _strip_position_metadata(metadata: dict) -> None:
        for key in (
            "positions",
            "_pdf_positions",
            "position_tag",
            "position_int",
            "bbox",
            "page_range",
        ):
            metadata.pop(key, None)

    @staticmethod
    def _truncate_text_to_token_budget(text: str, max_tokens: int) -> str:
        if max_tokens <= 0:
            return ""
        tokens = re.findall(r"\w+|[^\w\s]", text or "", flags=re.UNICODE)
        if len(tokens) <= max_tokens:
            return text
        return " ".join(tokens[:max_tokens]).strip()

    def _chunk_quality(self, chunk: EvidenceChunkRecord) -> ChunkQuality:
        token_count = chunk.token_count
        size_compliance = 1.0
        if token_count < self.config.child_min_tokens:
            size_compliance = token_count / max(self.config.child_min_tokens, 1)
        elif token_count > self.config.child_max_tokens:
            size_compliance = self.config.child_max_tokens / max(token_count, 1)
        block_types = chunk.metadata.get("block_types") or []
        table_count = int(chunk.metadata.get("table_count") or 0)
        unique_words = set(re.findall(r"\w+", chunk.text.lower()))
        all_words = re.findall(r"\w+", chunk.text.lower())
        duplicate_ratio = 1.0 - (len(unique_words) / max(len(all_words), 1))
        numeric_density = len(re.findall(r"\d", chunk.text)) / max(len(chunk.text), 1)
        citation_density = len(re.findall(r"\[(?:\d+|[A-Z][^\]]+)\]", chunk.text)) / max(token_count, 1)
        return ChunkQuality(
            size_compliance=max(0.0, min(1.0, size_compliance)),
            block_integrity=float(chunk.metadata.get("block_integrity", 1.0)),
            section_coherence=1.0 if chunk.metadata.get("section_path") else 0.6,
            overlap_ratio=0.0,
            duplicate_ratio=max(0.0, min(1.0, duplicate_ratio)),
            table_integrity=(1.0 if table_count > 0 and BlockType.TABLE.value in block_types else None),
            citation_density=citation_density,
            numeric_density=numeric_density,
            low_content=token_count < max(20, int(self.config.child_min_tokens * 0.25)),
        )

    def _document_kind(self, metadata: dict | None) -> DocumentKind:
        source = metadata or {}
        parse_quality = source.get("parse_quality") or {}
        pdf_trace = source.get("pdf_parse_trace") or {}
        inspection = pdf_trace.get("inspection") or {}
        if inspection.get("likely_scientific_paper"):
            return DocumentKind.ACADEMIC_PAPER
        if parse_quality.get("table_block_count", 0) > 0:
            return DocumentKind.TABLE_HEAVY
        content_type = str(source.get("content_type") or "").lower()
        if "html" in content_type:
            return DocumentKind.HTML_ARTICLE
        return DocumentKind.UNKNOWN

    def _sentence_window(self, text: str, *, tail: bool) -> str:
        if not text:
            return ""
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?。！？])\s+", text)
            if sentence.strip()
        ]
        if not sentences:
            return ""
        selected = (
            sentences[-self.config.overlap_sentences :]
            if tail
            else sentences[: self.config.overlap_sentences]
        )
        return " ".join(selected)
