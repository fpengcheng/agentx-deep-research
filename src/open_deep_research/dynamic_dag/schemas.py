"""Schemas for bounded dynamic DAG repair in AgentX v2."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from open_deep_research.dag.task_schema import ResearchTask


class DynamicEventType(str, Enum):
    COVERAGE_MISSING = "coverage_missing"
    COVERAGE_WEAK = "coverage_weak"
    COVERAGE_SHALLOW = "coverage_shallow"
    COVERAGE_CONTRADICTED = "coverage_contradicted"
    RETRIEVAL_EMPTY = "retrieval_empty"
    EVIDENCE_LOW_QUALITY = "evidence_low_quality"
    TASK_DEGRADED = "task_degraded"
    TASK_TIMEOUT = "task_timeout"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    MEMORY_HIT_HIGH = "memory_hit_high"
    BUDGET_PRESSURE = "budget_pressure"
    SYNTHESIS_GAP = "synthesis_gap"


class RepairDecision(str, Enum):
    NO_REPAIR = "no_repair"
    TARGETED_REPAIR = "targeted_repair"
    FULL_REPLAN = "full_replan"
    WRITE_GAP_NOTE = "write_gap_note"


class DynamicDAGActionType(str, Enum):
    ADD_TASK = "ADD_TASK"
    SKIP_TASK = "SKIP_TASK"
    WRITE_GAP_NOTE = "WRITE_GAP_NOTE"
    SOURCE_SWITCH = "SOURCE_SWITCH"
    FULL_REPLAN = "FULL_REPLAN"


@dataclass
class TaskDependency:
    source_task_id: str
    target_task_id: str
    dependency_type: str
    weight: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DynamicEvent:
    event_id: str
    event_type: DynamicEventType
    triggered_by: str
    affected_task_ids: list[str]
    affected_coverage_ids: list[str]
    severity: str
    reason: str
    evidence_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["event_type"] = self.event_type.value
        return payload


@dataclass
class DynamicDAGAction:
    action_id: str
    action_type: DynamicDAGActionType
    reason: str
    triggered_by: str
    target_task_ids: list[str]
    affected_coverage_ids: list[str]
    new_tasks: list[ResearchTask] = field(default_factory=list)
    modified_tasks: list[ResearchTask] = field(default_factory=list)
    budget_impact: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["action_type"] = self.action_type.value
        payload["new_tasks"] = [research_task_to_dict(task) for task in self.new_tasks]
        payload["modified_tasks"] = [
            research_task_to_dict(task) for task in self.modified_tasks
        ]
        return payload


@dataclass
class DAGRevision:
    revision_id: str
    parent_revision_id: str
    trigger_events: list[DynamicEvent]
    actions: list[DynamicDAGAction]
    reason: str
    created_at: str
    budget_impact: dict[str, Any]
    validation_result: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision_id": self.revision_id,
            "parent_revision_id": self.parent_revision_id,
            "trigger_events": [event.to_dict() for event in self.trigger_events],
            "actions": [action.to_dict() for action in self.actions],
            "reason": self.reason,
            "created_at": self.created_at,
            "budget_impact": self.budget_impact,
            "validation_result": self.validation_result,
        }


@dataclass
class BudgetState:
    run_id: str
    dynamic_revisions_used: int = 0
    gap_repair_rounds_used: int = 0
    dynamic_tasks_created: int = 0
    total_tasks: int = 0
    queries_by_coverage: dict[str, int] = field(default_factory=dict)
    new_evidence_by_coverage: dict[str, int] = field(default_factory=dict)
    budget_exhausted: bool = False
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairPolicyInput:
    events: list[DynamicEvent]
    budget_state: BudgetState
    provider_state: object | None
    coverage_state: object | None
    revision_count: int
    previous_failed_repairs: dict[str, int]


@dataclass
class RepairPolicyOutput:
    decision: RepairDecision
    reason: str
    selected_events: list[DynamicEvent]
    recommended_actions: list[str]
    budget_allowed: bool
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "reason": self.reason,
            "selected_events": [event.to_dict() for event in self.selected_events],
            "recommended_actions": self.recommended_actions,
            "budget_allowed": self.budget_allowed,
            "metadata": self.metadata,
        }


@dataclass
class EvidenceGapNote:
    coverage_id: str
    reason: str
    attempted_repairs: list[str]
    final_status: str
    writer_instruction: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def next_revision_id(revision_count: int) -> str:
    return f"DAG_REV_{revision_count:03d}"


def utc_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def research_task_to_dict(task: ResearchTask) -> dict[str, Any]:
    payload = asdict(task)
    state = payload.get("state")
    if hasattr(state, "value"):
        payload["state"] = state.value
    if payload.get("started_at") is not None:
        payload["started_at"] = task.started_at.isoformat()
    if payload.get("finished_at") is not None:
        payload["finished_at"] = task.finished_at.isoformat()
    if task.result is not None:
        payload["result"] = task.result.model_dump(mode="json")
    return payload

