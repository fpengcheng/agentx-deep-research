"""Artifact writers for synthesis outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from open_deep_research.synthesis.schemas import SynthesisFinding


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_synthesis_findings(
    findings: list[SynthesisFinding],
    output_path: str,
) -> Path:
    """Write synthesis findings artifact."""

    return _write_json(
        Path(output_path),
        [finding.to_dict() for finding in findings],
    )


def write_synthesis_trace(trace: dict[str, Any], output_path: str) -> Path:
    """Write synthesis trace artifact."""

    return _write_json(Path(output_path), trace)
