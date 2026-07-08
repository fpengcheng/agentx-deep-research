"""Per-URL fetch observability helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class FetchObservability:
    """Write fetch event logs and a compact summary file."""

    def __init__(self, trace_dir: str | Path) -> None:
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.trace_dir / "fetch_events.jsonl"
        self.summary_path = self.trace_dir / "fetch_summary.json"

    def append_event(self, payload: dict[str, Any]) -> None:
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def write_summary(self, payload: dict[str, Any]) -> None:
        self.summary_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
