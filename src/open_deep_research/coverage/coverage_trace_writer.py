"""Artifact writers for coverage planning and checking."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from open_deep_research.coverage.schemas import CoveragePlan, CoverageTrace


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_coverage_plan(coverage_plan: CoveragePlan, output_path: str) -> Path:
    """Write the coverage plan artifact."""

    return _write_json(
        Path(output_path),
        coverage_plan.model_dump(mode="json"),
    )


def write_coverage_trace(coverage_trace: CoverageTrace, output_path: str) -> Path:
    """Write the post-DAG coverage trace artifact."""

    return _write_json(
        Path(output_path),
        coverage_trace.model_dump(mode="json"),
    )
