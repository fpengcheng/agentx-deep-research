"""Title hierarchy chunking built on top of the existing paragraph-aware chunker."""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from datetime import UTC, datetime

from open_deep_research.evidence.document_models import EvidenceChunkRecord
from open_deep_research.ingestion.chunker import ChunkConfig, TextChunker
from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    stable_block_id,
)


class TitleHierarchyChunker:
    """Split a document by section hierarchy, then reuse token chunking within each section."""

    def __init__(
        self,
        *,
        token_config: ChunkConfig | None = None,
        include_heading_content: bool = True,
        min_title_blocks: int = 2,
    ) -> None:
        self.token_config = token_config or ChunkConfig()
        self.include_heading_content = include_heading_content
        self.min_title_blocks = min_title_blocks
        self._token_chunker = TextChunker(self.token_config)

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        sections = self._resolve_sections(blocks)
        if len(sections) < self.min_title_blocks:
            chunks = self._token_chunker.chunk_blocks(
                document_id=document_id,
                blocks=blocks,
                metadata=metadata,
            )
            for chunk in chunks:
                chunk.metadata["chunk_method"] = "token"
                chunk.metadata["chunk_method_resolved"] = "token"
            return chunks

        chunks: list[EvidenceChunkRecord] = []
        for section_path, section_blocks in sections:
            prepared_blocks = self._prepare_section_blocks(section_path, section_blocks)
            section_chunks = self._token_chunker.chunk_blocks(
                document_id=document_id,
                blocks=prepared_blocks,
                metadata=metadata,
            )
            for chunk in section_chunks:
                normalized_path = list(section_path)
                chunk.metadata["chunk_method"] = "title_hierarchy"
                chunk.metadata["section_path"] = normalized_path
                chunk.metadata["section_depth"] = len(normalized_path)
                if normalized_path and not chunk.section_title:
                    chunk.section_title = normalized_path[-1]
                if chunk.metadata.get("block_ids"):
                    chunk.chunk_hash = hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
            chunks.extend(section_chunks)
        return chunks

    def _resolve_sections(
        self,
        blocks: list[DocumentBlock],
    ) -> list[tuple[tuple[str, ...], list[DocumentBlock]]]:
        explicit_sections = self._group_by_explicit_section_path(blocks)
        if len(explicit_sections) >= self.min_title_blocks:
            return explicit_sections
        inferred_sections = self._group_by_heading_flow(blocks)
        if len(inferred_sections) >= self.min_title_blocks:
            return inferred_sections
        return []

    def _group_by_explicit_section_path(
        self,
        blocks: list[DocumentBlock],
    ) -> list[tuple[tuple[str, ...], list[DocumentBlock]]]:
        grouped: list[tuple[tuple[str, ...], list[DocumentBlock]]] = []
        current_path: tuple[str, ...] | None = None
        current_blocks: list[DocumentBlock] = []
        for block in blocks:
            if not block.text.strip():
                continue
            path = tuple(block.section_path) if block.section_path else None
            if not path:
                continue
            if current_path is None or path != current_path:
                if current_path is not None and current_blocks:
                    grouped.append((current_path, current_blocks))
                current_path = path
                current_blocks = [block]
            else:
                current_blocks.append(block)
        if current_path is not None and current_blocks:
            grouped.append((current_path, current_blocks))
        return grouped

    def _group_by_heading_flow(
        self,
        blocks: list[DocumentBlock],
    ) -> list[tuple[tuple[str, ...], list[DocumentBlock]]]:
        grouped: list[tuple[tuple[str, ...], list[DocumentBlock]]] = []
        stack: list[str] = []
        current_path: tuple[str, ...] | None = None
        current_blocks: list[DocumentBlock] = []

        for block in blocks:
            text = block.text.strip()
            if not text:
                continue
            if _is_title_like_block(block):
                level = _heading_level(block)
                title_text = _normalize_heading_text(text)
                if level <= 0:
                    level = 1
                stack = stack[: level - 1]
                stack.append(title_text)
                next_path = tuple(stack)
                if current_path is not None and current_blocks:
                    grouped.append((current_path, current_blocks))
                current_path = next_path
                current_blocks = [replace(block, section_path=list(next_path))]
                continue
            if current_path is None:
                continue
            current_blocks.append(
                replace(
                    block,
                    section_path=block.section_path or list(current_path),
                )
            )

        if current_path is not None and current_blocks:
            grouped.append((current_path, current_blocks))
        return grouped

    def _prepare_section_blocks(
        self,
        section_path: tuple[str, ...],
        blocks: list[DocumentBlock],
    ) -> list[DocumentBlock]:
        if not blocks:
            return []
        normalized_blocks = [
            replace(
                block,
                section_path=block.section_path or list(section_path),
            )
            for block in blocks
        ]
        if not self.include_heading_content or not section_path:
            return normalized_blocks
        first_block = normalized_blocks[0]
        if _is_title_like_block(first_block):
            return normalized_blocks
        synthetic_heading = DocumentBlock(
            block_id=stable_block_id(
                prefix=first_block.document_id or "DOC",
                index=0,
                block_type=BlockType.HEADING,
                text=section_path[-1],
            ),
            block_type=BlockType.HEADING,
            text=section_path[-1],
            document_id=first_block.document_id,
            section_path=list(section_path),
            page_num=first_block.page_num,
            char_start=first_block.char_start,
            char_end=first_block.char_start,
            source_url=first_block.source_url,
            layout_type=LayoutType.TITLE,
            parser_name=first_block.parser_name,
            parser_confidence=first_block.parser_confidence,
            metadata={**first_block.metadata, "synthetic_heading": True},
        )
        return [synthetic_heading, *normalized_blocks]


def _is_title_like_block(block: DocumentBlock) -> bool:
    text = block.text.strip()
    if not text:
        return False
    if block.block_type in {BlockType.TITLE, BlockType.HEADING, BlockType.ABSTRACT}:
        return True
    if block.layout_type == LayoutType.TITLE:
        return True
    if text.startswith("#"):
        return True
    if re.match(r"^(?:\d+\.)+\s+\S", text):
        return True
    if re.match(r"^第[一二三四五六七八九十\d]+[章节部分]\s*\S*", text):
        return True
    return "\n" not in text and len(text) <= 100 and text.endswith(":")


def _heading_level(block: DocumentBlock) -> int:
    text = block.text.strip()
    if block.section_path:
        return len(block.section_path)
    if text.startswith("#"):
        return min(len(text) - len(text.lstrip("#")), 6)
    numbered = re.match(r"^((?:\d+\.)+)\s+\S", text)
    if numbered:
        return min(numbered.group(1).count(".") + 1, 6)
    return 1


def _normalize_heading_text(text: str) -> str:
    normalized = text.lstrip("#").strip()
    return normalized or text.strip()


class TableAwareChunker:
    """Expand structured table blocks into one chunk per row when row metadata is available."""

    def __init__(self, *, token_config: ChunkConfig | None = None) -> None:
        self.token_config = token_config or ChunkConfig()
        self._token_chunker = TextChunker(self.token_config)

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        created_at = datetime.now(UTC).isoformat()
        chunks: list[EvidenceChunkRecord] = []
        for block in blocks:
            if block.block_type == BlockType.TABLE and block.table and block.table.rows:
                chunks.extend(
                    self._table_row_chunks(
                        document_id=document_id,
                        block=block,
                        created_at=created_at,
                        metadata=metadata,
                    )
                )
                continue
            fallback_chunks = self._token_chunker.chunk_blocks(
                document_id=document_id,
                blocks=[block],
                metadata=metadata,
            )
            for chunk in fallback_chunks:
                chunk.metadata.setdefault("chunk_method", "token")
                chunk.metadata.setdefault("chunk_method_resolved", "table_row")
            chunks.extend(fallback_chunks)
        return chunks

    def _table_row_chunks(
        self,
        *,
        document_id: str,
        block: DocumentBlock,
        created_at: str,
        metadata: dict | None,
    ) -> list[EvidenceChunkRecord]:
        header = block.table.header_rows[0] if block.table and block.table.header_rows else []
        rows = block.table.rows if block.table else []
        chunks: list[EvidenceChunkRecord] = []
        for row_index, row in enumerate(rows):
            if header and len(header) == len(row):
                text = "; ".join(f"{header[i]}: {row[i]}" for i in range(len(row)))
            else:
                text = "; ".join(row)
            chunk_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            chunk = EvidenceChunkRecord(
                chunk_id=f"{document_id}_TR{row_index:04d}_{chunk_hash[:10]}",
                document_id=document_id,
                text=text,
                section_title=block.section_path[-1] if block.section_path else None,
                page_num=block.page_num,
                char_start=block.char_start,
                char_end=block.char_end,
                token_count=TextChunker._count_tokens(text),
                chunk_hash=chunk_hash,
                created_at=created_at,
                metadata={
                    "chunk_method": "table_row",
                    "chunk_method_resolved": "table_row",
                    "row_index": row_index,
                    "block_ids": [block.block_id],
                    "block_types": [block.block_type.value],
                    "section_path": list(block.section_path),
                    "table_count": 1,
                    "source_metadata": metadata or {},
                    **block.to_chunk_metadata(),
                },
            )
            chunks.append(chunk)
        return chunks
