"""PDF parser fallback with inspection trace and PyMuPDF block extraction."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from open_deep_research.ingestion.html_parser import ParsedDocument
from open_deep_research.ingestion.pdf_parser import PDFParser, inspect_pdf


@dataclass
class PDFParserRouterConfig:
    enable_grobid_parser: bool = False
    grobid_server_url: str | None = None
    enable_marker_parser: bool = False
    marker_command: str | None = None
    pdf_max_pages: int = 80
    pdf_max_bytes: int = 30_000_000
    pdf_enable_ocr: bool = False


class PDFParseMethod(StrEnum):
    """Expanded parser backends for multi-route PDF parsing."""

    MARKER = "marker"
    GROBID = "grobid"
    PLAIN_TEXT = "plain_text"
    PADDLEOCR = "paddleocr"
    MINERU = "mineru"
    DOCLING = "docling"
    VLM = "vlm"
    AUTO = "auto"


class PDFParserRouter:
    """Fallback PDF parser used after the strong DeepDoc parser is unavailable."""

    parser_version = "pdf-router-v1"

    def __init__(
        self,
        config: PDFParserRouterConfig | None = None,
        *,
        pymupdf_parser: PDFParser | None = None,
    ) -> None:
        self.config = config or PDFParserRouterConfig()
        self.pymupdf_parser = pymupdf_parser or PDFParser()

    def parse_file(
        self,
        pdf_path: str | Path,
        *,
        content_type: str | None = "application/pdf",
    ) -> ParsedDocument:
        path = Path(pdf_path)
        attempts: list[dict] = []
        inspection = inspect_pdf(path)
        if inspection.page_count > self.config.pdf_max_pages:
            attempts.append(
                {
                    "parser": "router",
                    "status": "warning",
                    "reason": "pdf_max_pages_exceeded",
                }
            )
        if path.stat().st_size > self.config.pdf_max_bytes:
            attempts.append(
                {
                    "parser": "router",
                    "status": "warning",
                    "reason": "pdf_max_bytes_exceeded",
                }
            )

        parsed = self.pymupdf_parser.parse_file(path, content_type=content_type)
        pdf_trace = parsed.metadata.get("pdf_parse_trace", {})
        parser_attempts = [
            *attempts,
            *pdf_trace.get("parser_attempts", []),
        ]
        parsed.metadata["pdf_parse_trace"] = {
            **pdf_trace,
            "inspection": inspection.to_dict(),
            "parser_attempts": parser_attempts,
            "selected_parser": "pymupdf_blocks",
        }
        parsed.metadata["pdf_inspection"] = inspection.to_dict()
        return parsed

    def route_v2(
        self,
        pdf_path: str | Path,
        *,
        method: PDFParseMethod = PDFParseMethod.AUTO,
        fallback_chain: list[PDFParseMethod] | None = None,
    ) -> PDFParseMethod:
        """Return a preferred backend without changing the existing parse flow."""

        if method != PDFParseMethod.AUTO:
            return method
        chain = fallback_chain or self._default_fallback_chain()
        for backend in chain:
            if self._is_backend_available(backend):
                return backend
        return PDFParseMethod.PLAIN_TEXT

    def _default_fallback_chain(self) -> list[PDFParseMethod]:
        return [
            PDFParseMethod.MARKER,
            PDFParseMethod.DOCLING,
            PDFParseMethod.GROBID,
            PDFParseMethod.PLAIN_TEXT,
        ]

    def _is_backend_available(self, method: PDFParseMethod) -> bool:
        if method == PDFParseMethod.PLAIN_TEXT:
            return True
        if method == PDFParseMethod.MARKER:
            return self._check_marker_available()
        if method == PDFParseMethod.GROBID:
            return self._check_grobid_available()
        if method == PDFParseMethod.PADDLEOCR:
            return False
        if method == PDFParseMethod.MINERU:
            return False
        if method == PDFParseMethod.DOCLING:
            return self._check_docling_available()
        if method == PDFParseMethod.VLM:
            return False
        return False

    def _check_marker_available(self) -> bool:
        if not self.config.enable_marker_parser:
            return False
        return bool(self.config.marker_command)

    def _check_grobid_available(self) -> bool:
        if not self.config.enable_grobid_parser:
            return False
        return bool(self.config.grobid_server_url)

    @staticmethod
    def _check_docling_available() -> bool:
        try:
            __import__("docling.document_converter")
        except Exception:
            return False
        return True
