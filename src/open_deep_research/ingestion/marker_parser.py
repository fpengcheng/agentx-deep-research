"""Optional Marker parser adapter.

Marker support is routed as an optional external command and is skipped unless
explicitly configured by the caller.
"""

from __future__ import annotations

from pathlib import Path

from open_deep_research.ingestion.html_parser import ParsedDocument


class MarkerParser:
    parser_version = "marker-v1"

    def __init__(self, command: str | None = None) -> None:
        self.command = command

    def parse_file(self, pdf_path: str | Path) -> ParsedDocument:
        del pdf_path
        if not self.command:
            raise RuntimeError("command_not_configured")
        raise RuntimeError("marker_parser_not_implemented")
