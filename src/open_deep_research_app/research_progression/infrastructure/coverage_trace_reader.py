"""Coverage trace reader for research progression composite analysis."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class CoverageTraceReader:
    def read_coverage_trace(self, trace_dir: str) -> dict[str, Any]:
        trace_path = Path(trace_dir) / "coverage_trace.json"
        if not trace_path.exists():
            logger.warning(
                "coverage_trace_not_found", extra={"trace_dir": trace_dir}
            )
            return {}
        try:
            return json.loads(trace_path.read_text(encoding="utf-8"))
        except Exception:
            logger.exception("failed_to_read_coverage_trace")
            return {}

    def read_coverage_evidence_pack(self, trace_dir: str) -> dict[str, Any]:
        pack_path = Path(trace_dir) / "coverage_evidence_pack.json"
        if not pack_path.exists():
            logger.warning(
                "coverage_evidence_pack_not_found", extra={"trace_dir": trace_dir}
            )
            return {}
        try:
            return json.loads(pack_path.read_text(encoding="utf-8"))
        except Exception:
            logger.exception("failed_to_read_coverage_evidence_pack")
            return {}

    def get_coverage_item_keys(self, trace_dir: str) -> list[str]:
        trace = self.read_coverage_trace(trace_dir)
        items = trace.get("items", []) if isinstance(trace, dict) else []
        return [
            item.get("item_key", "")
            for item in items
            if isinstance(item, dict)
        ]

    def get_coverage_statuses(self, trace_dir: str) -> dict[str, str]:
        trace = self.read_coverage_trace(trace_dir)
        items = trace.get("items", []) if isinstance(trace, dict) else []
        statuses: dict[str, str] = {}
        for item in items:
            if isinstance(item, dict):
                key = item.get("item_key", "")
                status = item.get("status", "unknown")
                if key:
                    statuses[key] = status
        return statuses
