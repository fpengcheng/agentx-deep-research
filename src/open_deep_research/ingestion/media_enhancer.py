"""Media enhancement hooks for table/image evidence blocks."""

from __future__ import annotations

import base64
import binascii
import io
import logging
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from open_deep_research.ingestion.document_blocks import BlockType, DocumentBlock, LayoutType
from open_deep_research.ingestion.normalization.schemas import NormalizedVisualPayload
from open_deep_research.vlm.base import VisionModelProvider

logger = logging.getLogger(__name__)

PAGE_MARKDOWN_TRANSCRIPTION_PROFILE = "page_markdown_transcription_v1"
VISUAL_FIGURE_PARSE_PROFILE = "visual_figure_parse_v1"
VISUAL_FIGURE_PARSE_WITH_CONTEXT_PROFILE = "visual_figure_parse_with_context_v1"
EQUATION_LATEX_TRANSCRIPTION_PROFILE = "equation_latex_transcription_v1"


@dataclass(frozen=True)
class MediaPrompt:
    """Resolved VLM prompt and traceable profile."""

    profile: str
    prompt: str


class MediaEnhancer(Protocol):
    """Enhance table/image blocks without tying ingestion to a concrete API."""

    provider_name: str

    def enhance(
        self,
        blocks: list[DocumentBlock],
        *,
        document_path: str | Path | None = None,
        content_type: str | None = None,
    ) -> tuple[list[DocumentBlock], dict]: ...


@dataclass
class MockMediaEnhancer:
    """Deterministic media enhancer used for tests and API-free local runs."""

    provider_name: str = "mock_vlm_media_enhancer"
    descriptions: dict[str, str] = field(default_factory=dict)

    def enhance(
        self,
        blocks: list[DocumentBlock],
        *,
        document_path: str | Path | None = None,
        content_type: str | None = None,
    ) -> tuple[list[DocumentBlock], dict]:
        del document_path, content_type
        enhanced: list[DocumentBlock] = []
        events: list[dict] = []
        for block in blocks:
            if block.block_type not in {BlockType.TABLE, BlockType.IMAGE, BlockType.EQUATION}:
                enhanced.append(block)
                continue
            description = self.descriptions.get(block.block_id) or self._default_description(block)
            metadata = {
                **block.metadata,
                "media_enhancement_provider": self.provider_name,
                "media_enhancement_mocked": True,
            }
            enhanced.append(
                replace(
                    block,
                    image_description=block.image_description or description,
                    metadata=metadata,
                )
            )
            events.append(
                {
                    "block_id": block.block_id,
                    "block_type": block.block_type.value,
                    "status": "success",
                    "provider": self.provider_name,
                    "mocked": True,
                    "description_length": len(description),
                }
            )
        return enhanced, {
            "enabled": True,
            "provider": self.provider_name,
            "mocked": True,
            "event_count": len(events),
            "success_count": len(events),
            "events": events,
        }

    @staticmethod
    def _default_description(block: DocumentBlock) -> str:
        if block.block_type == BlockType.TABLE:
            caption = block.table.caption if block.table else None
            return f"Mock table description{f' for {caption}' if caption else ''}."
        return "Mock image description."


@dataclass
class VlmMediaEnhancer:
    """Real VLM-backed enhancer for parser media blocks."""

    provider: VisionModelProvider
    provider_name: str = "vlm_media_enhancer"
    max_media_blocks: int = 20

    def enhance(
        self,
        blocks: list[DocumentBlock],
        *,
        document_path: str | Path | None = None,
        content_type: str | None = None,
    ) -> tuple[list[DocumentBlock], dict]:
        enhanced: list[DocumentBlock] = []
        events: list[dict] = []
        media_calls = 0
        for block in blocks:
            if block.block_type not in {BlockType.TABLE, BlockType.IMAGE, BlockType.EQUATION}:
                enhanced.append(block)
                continue
            if media_calls >= self.max_media_blocks:
                enhanced.append(block)
                events.append(self._event(block, status="skipped", reason="max_media_blocks_reached"))
                continue

            image, mime_type, image_source = self._resolve_block_image(
                block=block,
                document_path=document_path,
                content_type=content_type,
            )
            if image is None:
                enhanced.append(block)
                events.append(self._event(block, status="skipped", reason="missing_image_input"))
                continue

            prompt_spec = self._prompt_for_block(
                block,
                document_path=document_path,
                content_type=content_type,
                context_above=str(block.metadata.get("context_above") or ""),
                context_below=str(block.metadata.get("context_below") or ""),
            )
            try:
                result = self.provider.describe_image(
                    image=image,
                    prompt=prompt_spec.prompt,
                    mime_type=mime_type,
                )
            except Exception as exc:
                logger.warning("VLM media enhancement failed for %s", block.block_id, exc_info=True)
                enhanced.append(block)
                events.append(
                    self._event(
                        block,
                        status="failed",
                        reason=str(exc),
                        provider=getattr(self.provider, "provider_name", None),
                        model=getattr(self.provider, "model_name", None),
                    )
                )
                continue

            media_calls += 1
            description = result.text.strip()
            payload = self._parse_payload(
                description,
                provider=result.provider,
                model=result.model,
                prompt_profile=prompt_spec.profile,
                image_source=image_source,
            )
            enhanced_text = self._enhanced_block_text(block, payload, description)
            metadata = {
                **block.metadata,
                "media_enhancement_provider": result.provider,
                "media_enhancement_model": result.model,
                "media_enhancement_mocked": False,
                "media_enhancement_image_source": image_source,
                "media_enhancement_total_tokens": result.total_tokens,
                "media_enhancement_prompt_profile": prompt_spec.profile,
                "media.description": enhanced_text,
                "media.visual_payload": payload,
                "media.visual_kind": payload.get("visual_kind") or block.block_type.value,
                "media.latex": str(payload.get("latex") or "").strip(),
                "latex": str(payload.get("latex") or "").strip(),
                "equation": str(payload.get("latex") or "").strip(),
            }
            table = self._enhanced_table(block, payload)
            enhanced.append(
                replace(
                    block,
                    text=enhanced_text or block.text,
                    table=table,
                    image_description=enhanced_text or block.image_description,
                    metadata=metadata,
                )
            )
            events.append(
                self._event(
                    block,
                    status="success",
                    provider=result.provider,
                    model=result.model,
                    description_length=len(enhanced_text),
                    total_tokens=result.total_tokens,
                    image_source=image_source,
                    prompt_profile=prompt_spec.profile,
                    visual_kind=payload.get("visual_kind"),
                )
            )

        return enhanced, {
            "enabled": True,
            "provider": self.provider_name,
            "mocked": False,
            "event_count": len(events),
            "success_count": sum(1 for event in events if event.get("status") == "success"),
            "events": events,
        }

    @staticmethod
    def _event(block: DocumentBlock, *, status: str, **extra: object) -> dict:
        return {
            "block_id": block.block_id,
            "block_type": block.block_type.value,
            "status": status,
            **{key: value for key, value in extra.items() if value is not None},
        }

    @staticmethod
    def _prompt_for_block(
        block: DocumentBlock,
        *,
        document_path: str | Path | None,
        content_type: str | None,
        context_above: str,
        context_below: str,
    ) -> MediaPrompt:
        """Build a DeepDoc-inspired visual parsing prompt for one media block."""

        if VlmMediaEnhancer._should_transcribe_page(
            block,
            document_path=document_path,
            content_type=content_type,
        ):
            return MediaPrompt(
                profile=PAGE_MARKDOWN_TRANSCRIPTION_PROFILE,
                prompt=VlmMediaEnhancer._page_markdown_transcription_prompt(block),
            )

        if block.block_type == BlockType.EQUATION:
            return MediaPrompt(
                profile=EQUATION_LATEX_TRANSCRIPTION_PROFILE,
                prompt=VlmMediaEnhancer._equation_latex_transcription_prompt(
                    block,
                    context_above=context_above,
                    context_below=context_below,
                ),
            )

        has_context = bool(context_above.strip() or context_below.strip())
        profile = (
            VISUAL_FIGURE_PARSE_WITH_CONTEXT_PROFILE
            if has_context
            else VISUAL_FIGURE_PARSE_PROFILE
        )
        return MediaPrompt(
            profile=profile,
            prompt=VlmMediaEnhancer._visual_figure_parse_prompt(
                block,
                context_above=context_above,
                context_below=context_below,
                include_context=has_context,
            ),
        )

    @staticmethod
    def _should_transcribe_page(
        block: DocumentBlock,
        *,
        document_path: str | Path | None,
        content_type: str | None,
    ) -> bool:
        if block.block_type != BlockType.IMAGE:
            return False
        metadata = block.metadata or {}
        image_ref = str(block.image_ref or metadata.get("media.ref") or "").lower()
        route = str(metadata.get("parser.image_extraction_route") or "").lower()
        source_parser = str(metadata.get("source_parser") or "").lower()
        parser_layout = str(metadata.get("parser.layout_label") or "").lower()
        visual_kind = str(metadata.get("media.visual_kind") or "").lower()
        text = (block.text or "").lower()
        is_pdf_input = VlmMediaEnhancer._is_pdf(content_type, document_path)
        return any(
            (
                image_ref.startswith("pdf-page-image://"),
                route == "pymupdf_page_render_fallback",
                source_parser == "pymupdf_blocks" and "image-only pdf page" in text,
                parser_layout == "page",
                visual_kind == "page",
                is_pdf_input and block.layout_type == LayoutType.BACKGROUND,
            )
        )

    @staticmethod
    def _page_markdown_transcription_prompt(block: DocumentBlock) -> str:
        page_num = block.page_num
        page_hint = "" if page_num is None else f"\nPage number: {page_num}\n"
        parser_text = (block.text or "").strip()[:3000]
        return (
            "You are a strict visual document transcription engine.\n\n"
            "Goal: transcribe the provided page image into clean Markdown for downstream "
            "document cleaning and chunking.\n\n"
            "Critical rules:\n"
            "- Use only content visible in the image.\n"
            "- Preserve the original language, reading order, headings, lists, numbers, "
            "labels, units, and table cells.\n"
            "- Do not translate, summarize, explain, or add examples.\n"
            "- Do not create a table unless an actual table is visible.\n"
            "- Mark unreadable content as unclear instead of guessing.\n"
            "- If no valid content is visible, return an empty transcribed_text value.\n\n"
            "Return exactly one JSON object with these keys:\n"
            "{\n"
            '  "visual_kind": "page",\n'
            '  "transcribed_text": "clean Markdown transcription of the page",\n'
            '  "markdown_table": "Markdown table if a dominant actual table is visible, otherwise empty",\n'
            '  "visible_text": ["verbatim visible text snippets"],\n'
            '  "data_points": ["visible table/chart data points or empty"],\n'
            '  "axes_labels": ["chart axis labels or empty"],\n'
            '  "legend_labels": ["chart legend labels or empty"],\n'
            '  "units": ["visible units or empty"],\n'
            '  "unclear_regions": ["unreadable or ambiguous visible regions"],\n'
            '  "confidence": "high|medium|low"\n'
            "}\n"
            f"{page_hint}"
            f"Existing parser text, if any:\n{parser_text}\n"
        )

    @staticmethod
    def _visual_figure_parse_prompt(
        block: DocumentBlock,
        *,
        context_above: str,
        context_below: str,
        include_context: bool,
    ) -> str:
        """Build the figure/table/chart prompt while preserving AgentX JSON output."""

        table_hint = ""
        if block.table is not None:
            table_hint = "\nExisting table text or parser table markdown:\n"
            table_hint += (block.table.markdown or block.table.html or "").strip()[:4000]
        context = ""
        if include_context:
            context = (
                "\nSurrounding context may be used only to disambiguate terms that "
                "are visible in the image. Do not add facts from context.\n\n"
                f"Context above:\n{context_above.strip()[:2000]}\n\n"
                f"Context below:\n{context_below.strip()[:2000]}\n"
            )
        parser_text = (block.text or "").strip()[:4000]
        return (
            "You are a visual document parser improving parsed document blocks.\n\n"
            "Goal: convert the visible content in the image into clean structured text "
            "that can be used by downstream document cleaning and chunking.\n\n"
            "Critical rules:\n"
            "- Use only information visible in the image.\n"
            "- Do not infer intent, causality, workflow, or background knowledge.\n"
            "- Preserve visible text, numbers, labels, units, table cells, and order.\n"
            "- Mark unreadable or uncertain values as unclear rather than guessing.\n"
            "- If surrounding context is provided, use it only for minimal term disambiguation.\n\n"
            "Decision rule:\n"
            "If the image contains explicit enumerable data units such as table rows, "
            "chart bars, line-series points, or pie segments, prioritize structured "
            "data extraction. Otherwise describe visible regions and text in stable "
            "top-to-bottom, left-to-right order.\n\n"
            "First classify the image as one of: table, chart, figure, page, screenshot, unknown.\n"
            "If it is a table, reconstruct the table as Markdown when possible.\n"
            "If it is a chart, extract title, axes, legends, units, and visible data points.\n"
            "If it is a page or screenshot, transcribe visible text in stable reading order.\n"
            "If it is a general figure, describe visible regions and labels in stable order.\n\n"
            "Return exactly one JSON object with these keys:\n"
            "{\n"
            '  "visual_kind": "table|chart|figure|page|screenshot|unknown",\n'
            '  "transcribed_text": "clean visible text or concise visual description",\n'
            '  "markdown_table": "Markdown table if an actual table is visible, otherwise empty",\n'
            '  "visible_text": ["verbatim visible text snippets"],\n'
            '  "data_points": ["visible chart/table data points or empty"],\n'
            '  "axes_labels": ["chart axis labels or empty"],\n'
            '  "legend_labels": ["chart legend labels or empty"],\n'
            '  "units": ["visible units or empty"],\n'
            '  "unclear_regions": ["unreadable or ambiguous visible regions"],\n'
            '  "confidence": "high|medium|low"\n'
            "}\n\n"
            f"Parser block type: {block.block_type.value}\n"
            f"Existing parser text:\n{parser_text}\n"
            f"{table_hint}"
            f"{context}"
        )

    @staticmethod
    def _equation_latex_transcription_prompt(
        block: DocumentBlock,
        *,
        context_above: str,
        context_below: str,
    ) -> str:
        parser_text = (block.text or "").strip()[:2000]
        context = ""
        if context_above.strip() or context_below.strip():
            context = (
                "\nSurrounding text is provided only to disambiguate symbols and equation numbers "
                "visible in the image. Do not derive or invent missing terms from context.\n\n"
                f"Context above:\n{context_above.strip()[:1000]}\n\n"
                f"Context below:\n{context_below.strip()[:1000]}\n"
            )
        return (
            "You are a strict mathematical formula transcription engine.\n\n"
            "Goal: read the equation image and convert the visible formula into valid LaTeX "
            "for KaTeX rendering and downstream document chunking.\n\n"
            "Critical rules:\n"
            "- Use only symbols visible in the image.\n"
            "- Preserve equation numbers such as (11) or (A.1) if visible.\n"
            "- Preserve subscripts, superscripts, Greek letters, hats, bars, roots, sums, "
            "fractions, matrices, parentheses, and alignment.\n"
            "- Do not explain the equation, translate it, simplify it, or infer missing terms.\n"
            "- If a symbol is unreadable, mark only that local symbol as \\mathrm{?}.\n"
            "- Return LaTeX without surrounding $$ delimiters in the latex field.\n\n"
            "Return exactly one JSON object with these keys:\n"
            "{\n"
            '  "visual_kind": "equation",\n'
            '  "latex": "KaTeX-compatible LaTeX transcription without $$ delimiters",\n'
            '  "transcribed_text": "same formula as readable plain text or LaTeX",\n'
            '  "visible_text": ["verbatim visible equation text snippets"],\n'
            '  "unclear_regions": ["unreadable or ambiguous symbols"],\n'
            '  "confidence": "high|medium|low"\n'
            "}\n\n"
            f"Existing parser OCR text:\n{parser_text}\n"
            f"{context}"
        )

    @staticmethod
    def _parse_payload(
        raw_text: str,
        *,
        provider: str | None = None,
        model: str | None = None,
        prompt_profile: str | None = None,
        image_source: str | None = None,
    ) -> dict:
        return NormalizedVisualPayload.from_model_output(
            raw_text,
            provider=provider,
            model=model,
            prompt_profile=prompt_profile,
            image_source=image_source,
        ).to_dict()

    @staticmethod
    def _string_list(value: object) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []

    @staticmethod
    def _enhanced_block_text(
        block: DocumentBlock,
        payload: dict,
        raw_description: str,
    ) -> str:
        if block.block_type == BlockType.EQUATION:
            latex = str(payload.get("latex") or "").strip()
            if latex:
                return VlmMediaEnhancer._format_latex_block(latex)
            transcribed = str(payload.get("transcribed_text") or "").strip()
            if transcribed:
                return transcribed
        parts: list[str] = []
        existing = (block.text or "").strip()
        if existing:
            parts.append(existing)
        markdown_table = str(payload.get("markdown_table") or "").strip()
        transcribed = str(payload.get("transcribed_text") or "").strip()
        if markdown_table and markdown_table not in parts:
            parts.append(markdown_table)
        if transcribed and transcribed not in parts:
            parts.append(transcribed)
        for label, key in (
            ("Visible text", "visible_text"),
            ("Data points", "data_points"),
            ("Axes", "axes_labels"),
            ("Legends", "legend_labels"),
            ("Units", "units"),
            ("Unclear regions", "unclear_regions"),
        ):
            values = payload.get(key) or []
            if values:
                parts.append(f"{label}: " + "; ".join(values))
        if not parts and raw_description.strip():
            parts.append(raw_description.strip())
        return "\n\n".join(parts).strip()

    @staticmethod
    def _format_latex_block(latex: str) -> str:
        text = latex.strip()
        if not text:
            return ""
        if text.startswith("$$") or text.startswith("\\["):
            return text
        return f"$$\n{text}\n$$"

    @staticmethod
    def _enhanced_table(block: DocumentBlock, payload: dict):
        if block.table is None:
            return None
        markdown_table = str(payload.get("markdown_table") or "").strip()
        if not markdown_table:
            return block.table
        return replace(block.table, markdown=markdown_table)

    def _resolve_block_image(
        self,
        *,
        block: DocumentBlock,
        document_path: str | Path | None,
        content_type: str | None,
    ) -> tuple[bytes | str | None, str, str | None]:
        pdf_document_path = (
            document_path
            if document_path and self._is_pdf(content_type, document_path) and block.has_position
            else None
        )
        if block.block_type == BlockType.EQUATION and pdf_document_path is not None:
            cropped = self._crop_pdf_block(document_path=pdf_document_path, block=block)
            if cropped:
                return cropped, "image/png", "pdf_position_crop"

        direct = self._direct_image_ref(block)
        if direct is not None:
            return direct, self._mime_type_for_ref(direct), "block_image_ref"

        if pdf_document_path is not None:
            cropped = self._crop_pdf_block(document_path=pdf_document_path, block=block)
            if cropped:
                return cropped, "image/png", "pdf_position_crop"
        return None, "image/png", None

    @staticmethod
    def _direct_image_ref(block: DocumentBlock) -> bytes | str | None:
        for key in (
            "media.artifact_path",
            "media.data_url",
            "image_data_url",
            "image_base64",
            "image_path",
        ):
            value = block.metadata.get(key)
            if value and VlmMediaEnhancer._is_supported_direct_image_ref(str(value)):
                return str(value)
        if block.image_ref and VlmMediaEnhancer._is_supported_direct_image_ref(block.image_ref):
            return block.image_ref
        return None

    @staticmethod
    def _is_supported_direct_image_ref(value: str) -> bool:
        ref = value.strip()
        if not ref:
            return False
        if ref.startswith("data:image/"):
            if ";base64," not in ref:
                return False
            header, encoded = ref.split(",", 1)
            mime_type = header.split(";", 1)[0].replace("data:", "").lower()
            if mime_type not in {"image/png", "image/jpeg", "image/jpg", "image/webp"}:
                return False
            try:
                payload = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError):
                return False
            return VlmMediaEnhancer._is_decodable_raster_image(payload)
        if os.path.exists(ref):
            try:
                with open(ref, "rb") as handle:
                    return VlmMediaEnhancer._is_decodable_raster_image(handle.read())
            except OSError:
                return False
        if ref.startswith(("http://", "https://")):
            # Remote HTML image URLs need a fetch/cache step before VLM. Passing
            # arbitrary URLs directly causes provider-specific 400s.
            return False
        try:
            payload = base64.b64decode(ref, validate=True)
        except (binascii.Error, ValueError):
            return False
        return VlmMediaEnhancer._is_decodable_raster_image(payload)

    @staticmethod
    def _is_decodable_raster_image(payload: bytes) -> bool:
        try:
            from PIL import Image
        except Exception:
            return bool(payload)
        try:
            with Image.open(io.BytesIO(payload)) as image:
                image.verify()
            return True
        except Exception:
            return False

    @staticmethod
    def _mime_type_for_ref(ref: bytes | str) -> str:
        if isinstance(ref, bytes):
            return "image/png"
        lowered = ref.lower()
        if lowered.startswith("data:image/jpeg") or lowered.endswith((".jpg", ".jpeg")):
            return "image/jpeg"
        if lowered.startswith("data:image/webp") or lowered.endswith(".webp"):
            return "image/webp"
        return "image/png"

    @staticmethod
    def _is_pdf(content_type: str | None, document_path: str | Path | None) -> bool:
        return "pdf" in (content_type or "").lower() or (
            document_path is not None and Path(document_path).suffix.lower() == ".pdf"
        )

    @staticmethod
    def _crop_pdf_block(*, document_path: str | Path, block: DocumentBlock) -> bytes | None:
        try:
            import fitz
        except Exception:
            return None

        positions = VlmMediaEnhancer._position_values(block)
        if not positions:
            return None

        first = positions[0]
        try:
            with fitz.open(str(document_path)) as doc:
                page_num = int(first[0])
                page_index = max(0, page_num - 1)
                if page_index >= len(doc):
                    return None
                page = doc[page_index]
                same_page = [position for position in positions if int(position[0]) == page_num]
                x0 = min(float(position[1]) for position in same_page)
                x1 = max(float(position[2]) for position in same_page)
                top = min(float(position[3]) for position in same_page)
                bottom = max(float(position[4]) for position in same_page)
                margin_x, margin_y, zoom = VlmMediaEnhancer._pdf_crop_options(block)
                rect = fitz.Rect(
                    x0 - margin_x,
                    top - margin_y,
                    x1 + margin_x,
                    bottom + margin_y,
                )
                rect = rect & page.rect
                if rect.is_empty or rect.width < 2 or rect.height < 2:
                    return None
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=rect, alpha=False)
                return pix.tobytes("png")
        except Exception:
            logger.debug("Failed to crop PDF media block %s", block.block_id, exc_info=True)
            return None

    @staticmethod
    def _position_values(block: DocumentBlock) -> list[tuple[int, float, float, float, float]]:
        if block.positions:
            return [
                (
                    int(position.page_num),
                    float(position.x0),
                    float(position.x1),
                    float(position.top),
                    float(position.bottom),
                )
                for position in block.positions
            ]
        if block.bbox is not None:
            return [
                (
                    int(block.bbox.page_num),
                    float(block.bbox.x0),
                    float(block.bbox.x1),
                    float(block.bbox.top),
                    float(block.bbox.bottom),
                )
            ]
        return []

    @staticmethod
    def _pdf_crop_options(block: DocumentBlock) -> tuple[float, float, float]:
        if block.block_type == BlockType.EQUATION:
            return 24.0, 14.0, 4.0
        return 0.0, 0.0, 2.0
