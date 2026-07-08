"""Schemas for coverage-level synthesis."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SynthesisFinding:
    """Coverage-level finding consumed by the coverage-aware writer."""

    finding_id: str
    coverage_ids: list[str]
    statement: str
    evidence_ids: list[str]
    confidence: str
    limitations: list[str] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    recommended_report_section: str = "Findings"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SynthesisResult:
    """Synthesis artifacts for one DAG run."""

    findings: list[SynthesisFinding]
    trace: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "findings": [finding.to_dict() for finding in self.findings],
            "trace": self.trace,
        }
