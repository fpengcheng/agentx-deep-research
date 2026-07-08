"""Optional GROBID parser adapter.

This module intentionally avoids hard dependency on a running GROBID service.
The router records a skipped/failed attempt when it is not configured.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from open_deep_research.ingestion.html_parser import ParsedDocument


@dataclass
class ParserAttempt:
    parser: str
    status: str
    reason: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "parser": self.parser,
            "status": self.status,
            "reason": self.reason,
        }


class GROBIDParser:
    parser_version = "grobid-tei-v1"

    def __init__(self, server_url: str | None = None) -> None:
        self.server_url = server_url

    def parse_file(self, pdf_path: str | Path) -> ParsedDocument:
        del pdf_path
        if not self.server_url:
            raise RuntimeError("server_not_configured")
        raise RuntimeError("grobid_parser_not_implemented")
