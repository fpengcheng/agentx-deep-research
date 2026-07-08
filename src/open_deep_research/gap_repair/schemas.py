"""Schemas for coverage gap repair."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class GapRepairTask:
    """One targeted high-priority coverage repair task."""

    repair_id: str
    coverage_id: str
    gap_type: str
    gap_reason: str
    follow_up_queries: list[str]
    preferred_source_families: list[str]
    max_rounds: int
    parent_task_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GapRepairRecord:
    """Execution record for one gap repair task."""

    repair_task: GapRepairTask
    retrieval_status: str
    provider: str
    source_count: int
    new_evidence_ids: list[int] = field(default_factory=list)
    error: str | None = None
    retrieval_broker_trace: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GapRepairSummary:
    """Aggregate repair summary written before writer execution."""

    attempted_repairs: int
    successful_repairs: int
    new_evidence_count: int
    records: list[GapRepairRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempted_repairs": self.attempted_repairs,
            "successful_repairs": self.successful_repairs,
            "new_evidence_count": self.new_evidence_count,
            "records": [record.to_dict() for record in self.records],
        }
