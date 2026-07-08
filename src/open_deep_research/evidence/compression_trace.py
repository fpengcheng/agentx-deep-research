"""Compression trace JSON writer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_compression_trace(trace_rows: list[dict[str, Any]], output_path: str) -> None:
    """Write compression trace rows as formatted JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(trace_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
