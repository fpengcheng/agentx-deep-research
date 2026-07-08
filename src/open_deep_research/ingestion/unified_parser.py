"""Unified strong parser facade for AgentX document ingestion."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from open_deep_research.ingestion.deepdoc_adapter import DeepDocPDFParser
from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    build_parse_quality_report,
)
from open_deep_research.ingestion.docx_parser import DOCXParser
from open_deep_research.ingestion.html_parser import HTMLParser, ParsedDocument
from open_deep_research.ingestion.markdown_parser import MarkdownParser
from open_deep_research.ingestion.paper_parser import apply_paper_structure
from open_deep_research.ingestion.pdf_parser import PDFParser, inspect_pdf
from open_deep_research.ingestion.pdf_parser_router import PDFParserRouter
from open_deep_research.ingestion.spreadsheet_parser import SpreadsheetParser


class UnifiedDocumentParser:
    """Single parser facade used by the strong ingestion path."""

    parser_version = "agentx-unified-parser-v1"

    def __init__(
        self,
        *,
        html_parser: HTMLParser | None = None,
        pdf_parser: PDFParserRouter | PDFParser | None = None,
        deepdoc_parser: DeepDocPDFParser | None = None,
        docx_parser: DOCXParser | None = None,
        markdown_parser: MarkdownParser | None = None,
        spreadsheet_parser: SpreadsheetParser | None = None,
        enable_deepdoc_pdf: bool = True,
    ) -> None:
        self.html_parser = html_parser or HTMLParser()
        self.pdf_parser = pdf_parser or PDFParserRouter()
        self.deepdoc_parser = deepdoc_parser or DeepDocPDFParser()
        self.docx_parser = docx_parser or DOCXParser()
        self.markdown_parser = markdown_parser or MarkdownParser()
        self.spreadsheet_parser = spreadsheet_parser or SpreadsheetParser()
        self.enable_deepdoc_pdf = enable_deepdoc_pdf

    def parse_file(self, path: str | Path, *, content_type: str | None = None) -> ParsedDocument:
        path = Path(path)
        resolved = self._content_type_for_path(path, content_type)
        if self._is_pdf(resolved, path):
            return self._parse_pdf(path, resolved)
        if self._is_docx(resolved, path):
            return self.docx_parser.parse_file(str(path), content_type=resolved)
        if self._is_markdown(resolved, path):
            return self.markdown_parser.parse(path.read_text(encoding="utf-8"), content_type=resolved)
        if self._is_spreadsheet(resolved, path):
            return self.spreadsheet_parser.parse_file(path, content_type=resolved)
        if self._is_html(resolved, path):
            return self.html_parser.parse(path.read_text(encoding="utf-8"), content_type=resolved)
        text = path.read_text(encoding="utf-8")
        return ParsedDocument(
            title=None,
            clean_text=text,
            content_type=resolved or "text/plain",
            **self._plain_text_blocks_payload(text, low_content=path.stat().st_size < 500),
        )

    def parse_text(self, payload: str, *, content_type: str | None = None) -> ParsedDocument:
        if self._is_html(content_type, None):
            return self.html_parser.parse(payload, content_type=content_type)
        if self._is_markdown(content_type, None):
            return self.markdown_parser.parse(payload, content_type=content_type)
        return ParsedDocument(
            title=None,
            clean_text=payload,
            content_type=content_type or "text/plain",
            **self._plain_text_blocks_payload(payload, low_content=len(payload or "") < 500),
        )

    def _parse_pdf(self, path: Path, content_type: str | None) -> ParsedDocument:
        attempts: list[dict] = []
        parser_mode, inspection_trace = self._deepdoc_parser_mode(path)
        if self.enable_deepdoc_pdf:
            availability = (
                self.deepdoc_parser.availability_status()
                if hasattr(self.deepdoc_parser, "availability_status")
                else {"available": True}
            )
            if not availability.get("available", True):
                attempts.append(
                    {
                        "parser": "deepdoc",
                        "status": "skipped",
                        "reason": "deepdoc_unavailable",
                        "availability": availability,
                    }
                )
            else:
                try:
                    parsed = self._parse_with_deepdoc(path, content_type, parser_mode)
                    parsed = self._with_unified_trace(
                        parsed,
                        [{
                            "parser": "deepdoc",
                            "status": "success",
                            "parser_mode": parser_mode,
                        }],
                        inspection_trace=inspection_trace,
                    )
                    return apply_paper_structure(parsed)
                except Exception as exc:
                    attempts.append({
                        "parser": "deepdoc",
                        "status": "failed",
                        "reason": str(exc),
                        "parser_mode": parser_mode,
                    })
        parsed = self.pdf_parser.parse_file(path, content_type=content_type)
        trace = dict(parsed.metadata.get("pdf_parse_trace") or {})
        inspection = trace.get("inspection") or inspection_trace
        parsed.metadata["pdf_parse_trace"] = {
            **trace,
            "parser_attempts": [*attempts, *(trace.get("parser_attempts") or [])],
            "selected_parser": trace.get("selected_parser") or "pymupdf_fallback",
            "fallback_used": bool(attempts),
            "inspection": inspection,
        }
        return apply_paper_structure(parsed)

    @staticmethod
    def _with_unified_trace(
        parsed: ParsedDocument,
        attempts: list[dict],
        *,
        inspection_trace: dict | None = None,
    ) -> ParsedDocument:
        trace = dict(parsed.metadata.get("pdf_parse_trace") or {})
        inspection = trace.get("inspection") or inspection_trace
        parsed.metadata["pdf_parse_trace"] = {
            **trace,
            "parser_attempts": [*attempts, *(trace.get("parser_attempts") or [])],
            "selected_parser": trace.get("selected_parser") or "deepdoc",
            "fallback_used": False,
            "inspection": inspection,
        }
        return parsed

    @staticmethod
    def _deepdoc_parser_mode(path: Path) -> tuple[str, dict | None]:
        try:
            inspection = inspect_pdf(path)
        except Exception:
            return "default", None
        inspection_trace = inspection.to_dict()
        if inspection.likely_scientific_paper:
            return "paper", inspection_trace
        return "default", inspection_trace

    def _parse_with_deepdoc(
        self,
        path: Path,
        content_type: str | None,
        parser_mode: str,
    ) -> ParsedDocument:
        parse_file = self.deepdoc_parser.parse_file
        if self._callable_accepts_kwarg(parse_file, "parser_mode"):
            return parse_file(path, content_type=content_type, parser_mode=parser_mode)
        return parse_file(path, content_type=content_type)

    @staticmethod
    def _callable_accepts_kwarg(callable_obj: Any, kwarg: str) -> bool:
        try:
            signature = inspect.signature(callable_obj)
        except (TypeError, ValueError):
            return True
        return any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD or parameter.name == kwarg
            for parameter in signature.parameters.values()
        )

    def _plain_text_blocks_payload(self, text: str, *, low_content: bool) -> dict:
        blocks: list[DocumentBlock] = []
        cursor = 0
        for index, paragraph in enumerate(part.strip() for part in (text or "").split("\n\n")):
            if not paragraph:
                cursor += 2
                continue
            char_start = (text or "").find(paragraph, cursor)
            if char_start < 0:
                char_start = cursor
            char_end = char_start + len(paragraph)
            cursor = char_end
            blocks.append(
                DocumentBlock(
                    block_id=f"TXT_B{index:04d}",
                    block_type=BlockType.PARAGRAPH,
                    text=paragraph,
                    char_start=char_start,
                    char_end=char_end,
                    parser_name=self.parser_version,
                )
            )
        parse_quality = build_parse_quality_report(parser=self.parser_version, blocks=blocks)
        return {
            "blocks": blocks,
            "parse_quality": parse_quality,
            "metadata": {
                "low_content": low_content,
                "parser": self.parser_version,
                "structured_blocks": [block.to_dict() for block in blocks],
                "parse_quality": parse_quality.to_dict(),
            },
        }

    @staticmethod
    def _content_type_for_path(path: Path, content_type: str | None) -> str | None:
        if content_type:
            return content_type
        suffix = path.suffix.lower()
        return {
            ".pdf": "application/pdf",
            ".html": "text/html",
            ".htm": "text/html",
            ".md": "text/markdown",
            ".markdown": "text/markdown",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xls": "application/vnd.ms-excel",
            ".csv": "text/csv",
        }.get(suffix)

    @staticmethod
    def _is_pdf(content_type: str | None, path: Path | None) -> bool:
        return "pdf" in (content_type or "").lower() or (path is not None and path.suffix.lower() == ".pdf")

    @staticmethod
    def _is_html(content_type: str | None, path: Path | None) -> bool:
        return "html" in (content_type or "").lower() or (path is not None and path.suffix.lower() in {".html", ".htm"})

    @staticmethod
    def _is_markdown(content_type: str | None, path: Path | None) -> bool:
        normalized = (content_type or "").lower()
        return "markdown" in normalized or (path is not None and path.suffix.lower() in {".md", ".markdown"})

    @staticmethod
    def _is_docx(content_type: str | None, path: Path | None) -> bool:
        normalized = (content_type or "").lower()
        return "wordprocessingml" in normalized or (path is not None and path.suffix.lower() == ".docx")

    @staticmethod
    def _is_spreadsheet(content_type: str | None, path: Path | None) -> bool:
        normalized = (content_type or "").lower()
        return (
            "spreadsheet" in normalized
            or "excel" in normalized
            or "csv" in normalized
            or (path is not None and path.suffix.lower() in {".xlsx", ".xls", ".csv"})
        )
