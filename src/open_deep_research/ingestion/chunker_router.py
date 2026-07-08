"""Chunking strategy router for document-backed evidence ingestion."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from open_deep_research.evidence.document_models import EvidenceChunkRecord
from open_deep_research.ingestion.chunker import ChunkConfig, TextChunker
from open_deep_research.ingestion.chunker_title import _is_title_like_block
from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock

logger = logging.getLogger(__name__)


class ChunkMethod(StrEnum):
    """Supported chunking strategies."""

    AUTO = "auto"
    TOKEN = "token"
    TITLE_HIERARCHY = "title_hierarchy"
    TABLE_ROW = "table_row"
    PAPER_SECTION = "paper_section"
    PRESENTATION_PAGE = "presentation_page"
    QA_PAIR = "qa_pair"


@dataclass
class ChunkerRouterConfig:
    """Routing and strategy-level settings for chunk selection."""

    method: ChunkMethod = ChunkMethod.AUTO
    token_config: ChunkConfig = field(default_factory=ChunkConfig)
    include_heading_content: bool = True
    min_title_blocks: int = 2
    enable_parent_child_chunks: bool = False
    parent_max_tokens: int = 2200


class ChunkerRouter:
    """Select a chunking strategy while preserving the existing chunker contract."""

    def __init__(self, config: ChunkerRouterConfig | None = None) -> None:
        self.config = config or ChunkerRouterConfig()
        self._token_chunker = TextChunker(self.config.token_config)

    def chunk(
        self,
        *,
        document_id: str,
        text: str,
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        chunks = self._token_chunker.chunk(
            document_id=document_id,
            text=text,
            metadata=metadata,
        )
        for chunk in chunks:
            chunk.metadata["chunk_method"] = ChunkMethod.TOKEN.value
            chunk.metadata["chunk_method_resolved"] = ChunkMethod.TOKEN.value
        if self.config.enable_parent_child_chunks:
            chunks = self._attach_parent_child_structure(
                document_id=document_id,
                chunks=chunks,
            )
        return chunks

    def chunk_blocks(
        self,
        *,
        document_id: str,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> list[EvidenceChunkRecord]:
        method = self.resolve_method(blocks=blocks, metadata=metadata)
        if method == ChunkMethod.TITLE_HIERARCHY:
            from open_deep_research.ingestion.chunker_title import TitleHierarchyChunker

            chunker = TitleHierarchyChunker(
                token_config=self.config.token_config,
                include_heading_content=self.config.include_heading_content,
                min_title_blocks=self.config.min_title_blocks,
            )
            chunks = chunker.chunk_blocks(
                document_id=document_id,
                blocks=blocks,
                metadata=metadata,
            )
        elif method == ChunkMethod.TABLE_ROW:
            from open_deep_research.ingestion.chunker_title import TableAwareChunker

            chunker = TableAwareChunker(token_config=self.config.token_config)
            chunks = chunker.chunk_blocks(
                document_id=document_id,
                blocks=blocks,
                metadata=metadata,
            )
        else:
            if method != ChunkMethod.TOKEN:
                logger.warning("Chunk method %s not implemented; falling back to token chunking", method)
            chunks = self._token_chunker.chunk_blocks(
                document_id=document_id,
                blocks=blocks,
                metadata=metadata,
            )

        for chunk in chunks:
            chunk.metadata.setdefault("chunk_method", method.value if method == ChunkMethod.TITLE_HIERARCHY else ChunkMethod.TOKEN.value)
            chunk.metadata["chunk_method_resolved"] = method.value
        if self.config.enable_parent_child_chunks:
            chunks = self._attach_parent_child_structure(
                document_id=document_id,
                chunks=chunks,
            )
        return chunks

    def resolve_method(
        self,
        *,
        blocks: list[DocumentBlock],
        metadata: dict | None = None,
    ) -> ChunkMethod:
        """Resolve the effective chunking strategy for structured blocks."""

        if self.config.method != ChunkMethod.AUTO:
            return self.config.method
        if self._should_use_title_hierarchy(blocks):
            return ChunkMethod.TITLE_HIERARCHY
        document_type = str((metadata or {}).get("document_type") or "").lower()
        content_type = str((metadata or {}).get("content_type") or "").lower()
        if any(token in document_type for token in ("ppt", "presentation")):
            return ChunkMethod.PRESENTATION_PAGE
        if any(token in document_type for token in ("qa", "faq")):
            return ChunkMethod.QA_PAIR
        if any(token in document_type for token in ("csv", "xlsx", "spreadsheet")):
            return ChunkMethod.TABLE_ROW
        if "presentation" in content_type:
            return ChunkMethod.PRESENTATION_PAGE
        return ChunkMethod.TOKEN

    def _should_use_title_hierarchy(self, blocks: list[DocumentBlock]) -> bool:
        section_paths = {
            tuple(block.section_path)
            for block in blocks
            if block.section_path
            and block.block_type != BlockType.HEADER_FOOTER
        }
        if len(section_paths) >= self.config.min_title_blocks:
            return True
        title_like_count = sum(1 for block in blocks if _is_title_like_block(block))
        return title_like_count >= self.config.min_title_blocks

    def _attach_parent_child_structure(
        self,
        *,
        document_id: str,
        chunks: list[EvidenceChunkRecord],
    ) -> list[EvidenceChunkRecord]:
        if not chunks:
            return chunks

        grouped: dict[tuple[str, ...], list[EvidenceChunkRecord]] = {}
        for chunk in chunks:
            section_path = tuple(chunk.metadata.get("section_path") or [])
            if not section_path and chunk.section_title:
                section_path = (chunk.section_title,)
            grouped.setdefault(section_path, []).append(chunk)

        created_at = datetime.now(UTC).isoformat()
        parents: list[EvidenceChunkRecord] = []
        for index, (section_path, section_children) in enumerate(grouped.items()):
            if len(section_children) <= 1:
                section_children[0].metadata.setdefault("chunk_level", "child")
                continue
            parent_text = "\n\n".join(child.text for child in section_children).strip()
            if TextChunker._count_tokens(parent_text) > self.config.parent_max_tokens:
                parent_text = " ".join(
                    parent_text.split()[: self.config.parent_max_tokens]
                )
            chunk_hash = hashlib.sha256(parent_text.encode("utf-8")).hexdigest()
            page_nums = [
                page_num
                for page_num in (child.page_num for child in section_children)
                if page_num is not None
            ]
            parent_chunk = EvidenceChunkRecord(
                chunk_id=f"{document_id}_RP{index:04d}_{chunk_hash[:10]}",
                document_id=document_id,
                text=parent_text,
                section_title=section_path[-1] if section_path else section_children[0].section_title,
                page_num=min(page_nums) if page_nums else None,
                char_start=section_children[0].char_start,
                char_end=section_children[-1].char_end,
                token_count=TextChunker._count_tokens(parent_text),
                chunk_hash=chunk_hash,
                created_at=created_at,
                metadata={
                    "chunk_method": section_children[0].metadata.get("chunk_method", ChunkMethod.TOKEN.value),
                    "chunk_method_resolved": section_children[0].metadata.get("chunk_method_resolved", ChunkMethod.TOKEN.value),
                    "chunk_level": "parent",
                    "retrieval_role": "section_overview",
                    "child_chunk_ids": [child.chunk_id for child in section_children],
                    "section_path": list(section_path),
                    "page_range": [min(page_nums), max(page_nums)] if page_nums else None,
                    "should_cite": False,
                    "source_metadata": section_children[0].metadata.get("source_metadata", {}),
                },
            )
            parents.append(parent_chunk)
            for child in section_children:
                child.metadata["chunk_level"] = "child"
                child.metadata["retrieval_role"] = "claim_evidence"
                child.metadata["parent_chunk_id"] = parent_chunk.chunk_id
        return [*parents, *chunks]
