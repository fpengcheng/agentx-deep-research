"""Build retrieval-only text fields for AgentX evidence chunks.

The builder keeps ``EvidenceChunkRecord.text`` as the display/citation source
and stores retrieval-enhanced fields under ``metadata["retrieval_text"]``.
Dense embeddings consume natural-language ``embedding_text``; sparse retrieval
consumes field-enhanced ``fts_text`` and token features.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from open_deep_research.evidence.document_models import (
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.retrieval.tokenizer import AgentXRetrievalTokenizer, unique_tokens

RETRIEVAL_TEXT_BUILDER_VERSION = "agentx-retrieval-text-v1"


@dataclass(frozen=True)
class RetrievalTextPayload:
    display_text: str
    embedding_text: str
    fts_text: str
    token_features: dict[str, list[str]] = field(default_factory=dict)
    important_terms: list[str] = field(default_factory=list)
    builder_version: str = RETRIEVAL_TEXT_BUILDER_VERSION
    embedding_text_hash: str = ""
    fts_text_hash: str = ""

    def to_metadata(self) -> dict[str, Any]:
        return {
            "display_text": self.display_text,
            "embedding_text": self.embedding_text,
            "fts_text": self.fts_text,
            "token_features": self.token_features,
            "important_terms": self.important_terms,
            "builder_version": self.builder_version,
            "embedding_text_hash": self.embedding_text_hash,
            "fts_text_hash": self.fts_text_hash,
        }


class RetrievalTextBuilder:
    """Construct AgentX-local retrieval fields for one chunk."""

    version = RETRIEVAL_TEXT_BUILDER_VERSION

    def __init__(self, *, tokenizer: AgentXRetrievalTokenizer | None = None) -> None:
        self.tokenizer = tokenizer or AgentXRetrievalTokenizer()

    def build(self, *, document: DocumentRecord, chunk: EvidenceChunkRecord) -> RetrievalTextPayload:
        metadata = dict(chunk.metadata or {})
        title = str(document.title or metadata.get("title") or "").strip()
        section = self._section_text(chunk)
        block_types = [str(item) for item in metadata.get("block_types") or [] if item]
        block_type = self._dominant_block_type(block_types)
        important_terms = self._important_terms(metadata=metadata, block_type=block_type, section=section)
        token_features = self._token_features(
            title=title,
            section=section,
            content=chunk.text,
            metadata=metadata,
            important_terms=important_terms,
        )
        embedding_text = self._embedding_text(
            document=document,
            chunk=chunk,
            title=title,
            section=section,
            block_type=block_type,
            important_terms=important_terms,
            metadata=metadata,
        )
        fts_text = self._fts_text(
            title=title,
            section=section,
            content=chunk.text,
            metadata=metadata,
            token_features=token_features,
            important_terms=important_terms,
        )
        return RetrievalTextPayload(
            display_text=chunk.text,
            embedding_text=embedding_text,
            fts_text=fts_text,
            token_features=token_features,
            important_terms=important_terms,
            embedding_text_hash=self._stable_hash(embedding_text),
            fts_text_hash=self._stable_hash(fts_text),
        )

    def attach_to_chunks(
        self,
        *,
        document: DocumentRecord,
        chunks: list[EvidenceChunkRecord],
    ) -> list[EvidenceChunkRecord]:
        enriched: list[EvidenceChunkRecord] = []
        for chunk in chunks:
            payload = self.build(document=document, chunk=chunk)
            metadata = {**chunk.metadata, "retrieval_text": payload.to_metadata()}
            enriched.append(chunk.model_copy(update={"metadata": metadata}))
        return enriched

    def _token_features(
        self,
        *,
        title: str,
        section: str,
        content: str,
        metadata: dict[str, Any],
        important_terms: list[str],
    ) -> dict[str, list[str]]:
        title_tokens = self.tokenizer.tokenize(title)
        section_tokens = self.tokenizer.tokenize(section)
        content_tokens = self.tokenizer.tokenize(content)
        important_tokens = self.tokenizer.tokenize(" ".join(important_terms))
        table_text = " ".join(self._string_values(metadata, "table_columns", "caption_texts", "table_sources"))
        visual_text = " ".join(
            self._string_values(
                metadata,
                "media_descriptions",
                "visual_kinds",
                "visible_text",
                "visual_data_points",
                "visual_axes_labels",
                "visual_legend_labels",
                "visual_units",
            )
        )
        table_tokens = self.tokenizer.tokenize(table_text)
        visual_tokens = self.tokenizer.tokenize(visual_text)
        entity_tokens = self.tokenizer.tokenize(" ".join([title, section, *important_terms]))
        numeric_tokens = self._numeric_terms(" ".join([content, table_text, visual_text]))
        return {
            "title_tks": title_tokens.tokens,
            "title_sm_tks": title_tokens.fine_tokens,
            "section_tks": section_tokens.tokens,
            "content_ltks": content_tokens.tokens,
            "content_sm_ltks": content_tokens.fine_tokens,
            "important_kwd": important_terms,
            "important_tks": unique_tokens([*important_tokens.tokens, *important_tokens.fine_tokens]),
            "table_tks": unique_tokens([*table_tokens.tokens, *table_tokens.fine_tokens]),
            "visual_tks": unique_tokens([*visual_tokens.tokens, *visual_tokens.fine_tokens]),
            "entity_tks": unique_tokens([*entity_tokens.tokens, *entity_tokens.fine_tokens]),
            "numeric_tks": numeric_tokens,
        }

    def _embedding_text(
        self,
        *,
        document: DocumentRecord,
        chunk: EvidenceChunkRecord,
        title: str,
        section: str,
        block_type: str,
        important_terms: list[str],
        metadata: dict[str, Any],
    ) -> str:
        lines = [
            f"Document: {title}" if title else "",
            f"Source type: {document.source_family}" if document.source_family else "",
            f"Source quality: {document.source_quality_tier}" if document.source_quality_tier else "",
            f"Section: {section}" if section else "",
            f"Block type: {block_type}" if block_type else "",
            f"Page: {chunk.page_num}" if chunk.page_num is not None else "",
        ]
        table_columns = self._string_values(metadata, "table_columns")
        captions = self._string_values(metadata, "caption_texts")
        visual_descriptions = self._string_values(metadata, "media_descriptions")
        if important_terms:
            lines.append(f"Important context: {', '.join(important_terms[:24])}")
        if table_columns:
            lines.append(f"Table columns: {', '.join(table_columns[:24])}")
        if captions:
            lines.append(f"Caption: {'; '.join(captions[:4])}")
        lines.extend(["", "Content:", chunk.text.strip()])
        if visual_descriptions:
            lines.extend(["", "Visual description:", "\n".join(visual_descriptions[:4])])
        return self._clip_text("\n".join(line for line in lines if line != ""), max_chars=6000)

    def _fts_text(
        self,
        *,
        title: str,
        section: str,
        content: str,
        metadata: dict[str, Any],
        token_features: dict[str, list[str]],
        important_terms: list[str],
    ) -> str:
        captions = self._string_values(metadata, "caption_texts")
        table_columns = self._string_values(metadata, "table_columns")
        visual_terms = token_features.get("visual_tks", [])
        sections = [
            content,
            self._repeat_field("TITLE", title, 5),
            self._repeat_field("SECTION", section, 4),
            self._repeat_field("IMPORTANT", " ".join(important_terms), 8),
            self._repeat_field("CAPTION", " ".join(captions), 4),
            self._repeat_field("TABLE_FIELDS", " ".join(table_columns), 5),
            self._repeat_field("VISUAL", " ".join(visual_terms), 3),
            "TOKENS:\n"
            + " ".join(
                unique_tokens(
                    [
                        *token_features.get("title_tks", []),
                        *token_features.get("section_tks", []),
                        *token_features.get("content_ltks", [])[:120],
                        *token_features.get("content_sm_ltks", [])[:160],
                        *token_features.get("table_tks", [])[:80],
                        *token_features.get("numeric_tks", [])[:80],
                    ]
                )
            ),
        ]
        return self._clip_text("\n\n".join(section for section in sections if section.strip()), max_chars=12000)

    def _important_terms(self, *, metadata: dict[str, Any], block_type: str, section: str) -> list[str]:
        terms: list[str] = []
        for item in metadata.get("important_kwd") or []:
            terms.append(str(item))
        block_types = {str(item).lower() for item in metadata.get("block_types") or []}
        normalized_section = section.lower()
        if block_type == "abstract" or "abstract" in block_types or "摘要" in section:
            terms.extend(["abstract", "summary", "summarize", "overview", "摘要", "总结", "概括", "要点"])
        if block_type == "table" or "table" in block_types or metadata.get("table_count"):
            terms.extend(["table", "metric", "data", "comparison", "trend", "表格", "指标", "数据", "对比", "趋势"])
        if (
            block_type in {"image", "figure"}
            or bool({"image", "figure"} & block_types)
            or metadata.get("image_count")
            or metadata.get("has_visual")
        ):
            terms.extend(["figure", "image", "chart", "diagram", "visual", "图", "图片", "图表", "趋势图", "结构图"])
        if block_type == "equation" or "equation" in block_types or metadata.get("equation_count"):
            terms.extend(["equation", "formula", "matrix", "derivation", "公式", "方程", "矩阵", "推导"])
        if any(token in normalized_section for token in ("method", "方法", "实验")):
            terms.extend(["method", "methodology", "approach", "方法", "实验", "流程"])
        if any(token in normalized_section for token in ("result", "discussion", "conclusion", "结果", "讨论", "结论")):
            terms.extend(["result", "finding", "evaluation", "结果", "发现", "评估", "结论"])
        return unique_tokens(terms)

    @staticmethod
    def _section_text(chunk: EvidenceChunkRecord) -> str:
        metadata = chunk.metadata or {}
        section_path = metadata.get("section_path")
        if isinstance(section_path, list) and section_path:
            return " / ".join(str(item) for item in section_path if item)
        return str(chunk.section_title or "").strip()

    @staticmethod
    def _dominant_block_type(block_types: list[str]) -> str:
        normalized = [item.strip().lower() for item in block_types if item]
        for candidate in ("abstract", "table", "image", "figure", "heading", "reference"):
            if candidate in normalized:
                return candidate
        return normalized[0] if normalized else ""

    @staticmethod
    def _string_values(metadata: dict[str, Any], *keys: str) -> list[str]:
        values: list[str] = []
        for key in keys:
            raw = metadata.get(key)
            candidates = raw if isinstance(raw, list) else [raw]
            for candidate in candidates:
                if isinstance(candidate, list):
                    values.extend(str(item) for item in candidate if item)
                elif isinstance(candidate, dict):
                    values.append(json.dumps(candidate, ensure_ascii=False, sort_keys=True))
                elif candidate:
                    values.append(str(candidate))
        return unique_tokens(values)

    @staticmethod
    def _numeric_terms(text: str) -> list[str]:
        import re

        return unique_tokens(re.findall(r"\b\d{4}\b|\b\d+(?:[.,]\d+)?%?\b", text or ""))

    @staticmethod
    def _repeat_field(name: str, value: str, weight: int) -> str:
        value = (value or "").strip()
        if not value:
            return ""
        return f"{name}:\n" + " ".join([value] * max(1, weight))

    @staticmethod
    def _stable_hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def _clip_text(text: str, *, max_chars: int) -> str:
        if len(text) <= max_chars:
            return text
        clipped = text[:max_chars].rsplit(" ", 1)[0].strip()
        return clipped or text[:max_chars].strip()
