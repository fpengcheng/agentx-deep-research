"""Schemas for DAG plans, runtime tasks, and task outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskPriority(str, Enum):
    """Priority labels emitted by the DAG planner."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TaskType(str, Enum):
    """Supported DAG task types."""

    RESEARCH = "research"
    ANALYSIS = "analysis"
    SYNTHESIS = "synthesis"
    GAP_REPAIR = "gap_repair"


class TaskExpectedOutput(BaseModel):
    """Planner-provided expectation for a task's output."""

    summary: str = Field(description="What the task should produce.")
    must_include: list[str] = Field(
        default_factory=list,
        description="Important elements that must be included in the task result.",
    )
    output_format: str = Field(
        default="structured_research_summary",
        description="Expected output format identifier.",
    )


class DAGTaskPlan(BaseModel):
    """Structured planner output for a single DAG task."""

    task_id: str = Field(description="Unique id, e.g. T1 or T_SYN.")
    title: str = Field(description="Short human-readable task title.")
    task_type: TaskType = Field(description="Task type.")
    objective: str = Field(description="What this task must accomplish.")
    query: str = Field(description="Searchable query or execution instruction.")
    dependencies: list[str] = Field(
        default_factory=list,
        description="Upstream task ids that this task depends on.",
    )
    dependency_reason: str = Field(
        description="Why this dependency edge is needed."
    )
    expected_output: TaskExpectedOutput = Field(
        description="Expected output contract for the task."
    )
    priority: TaskPriority = Field(
        default=TaskPriority.MEDIUM,
        description="Execution priority hint.",
    )
    coverage_ids: list[str] = Field(
        default_factory=list,
        description="Coverage item ids this task is responsible for.",
    )
    preferred_source_families: list[str] = Field(
        default_factory=list,
        description="Preferred source families for future source-aware retrieval.",
    )


class DAGPlan(BaseModel):
    """Top-level planner output for DAG research execution."""

    plan_id: str = Field(description="Unique identifier for the DAG plan.")
    user_goal: str = Field(description="Research goal derived from the user brief.")
    planning_rationale: str = Field(description="Why the task graph is shaped this way.")
    tasks: list[DAGTaskPlan] = Field(
        description="All tasks in the static DAG.",
        min_length=1,
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description="Open issues the planner wants to note.",
    )
    coverage_plan_id: str | None = Field(
        default=None,
        description="Coverage plan id used to shape this DAG plan.",
    )
    fallback_tasks: list[DAGTaskPlan] = Field(
        default_factory=list,
        description=(
            "Optional backup tasks that execute when the main DAG leaves "
            "high-priority coverage gaps. Each fallback task targets a specific "
            "gap with an alternative search strategy."
        ),
    )


class TaskState(str, Enum):
    """Runtime task lifecycle states."""

    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RETRYING = "RETRYING"
    DEGRADED = "DEGRADED"
    SKIPPED = "SKIPPED"
    FORCED_SYNTHESIS = "FORCED_SYNTHESIS"


class SourceReference(BaseModel):
    """Normalized source metadata collected from a task."""

    title: str
    url: str
    snippet: str = ""


class KeyFinding(BaseModel):
    """Structured key finding for a task output."""

    finding: str
    evidence: str = ""
    source_hint: str = ""
    confidence: str = "medium"


class TokenUsage(BaseModel):
    """Best-effort token usage tracking."""

    input_tokens: int = 0
    output_tokens: int = 0


class TaskOutput(BaseModel):
    """Unified task output consumed by aggregation and final report generation."""

    task_id: str
    task_type: str
    status: str
    summary: str
    key_findings: list[KeyFinding] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)
    raw_notes: str = ""
    open_questions: list[str] = Field(default_factory=list)
    confidence: str = "medium"
    retrieval_status: str = "failed"
    search_provider: str = ""
    fallback_used: bool = False
    source_count: int = 0
    effective_source_count: int = 0
    evidence_ids: list[int] = Field(default_factory=list)
    coverage_ids: list[str] = Field(default_factory=list)
    evidence_quality: str = "none"
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_seconds: float = 0.0
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass
class ResearchTask:
    """Runtime task object managed by the async DAG executor."""

    task_id: str
    title: str
    task_type: str
    objective: str
    query: str
    dependencies: list[str] = field(default_factory=list)
    dependency_reason: str = ""
    expected_output: dict[str, Any] = field(default_factory=dict)
    priority: str = TaskPriority.MEDIUM.value
    coverage_ids: list[str] = field(default_factory=list)
    preferred_source_families: list[str] = field(default_factory=list)
    allow_memory_recall: bool = True
    allow_gap_repair: bool = True
    parent_task_ids: list[str] = field(default_factory=list)
    triggered_by: str | None = None
    dynamic_revision_id: str | None = None
    state: TaskState = TaskState.PENDING
    retry_count: int = 0
    max_retries: int = 2
    result: TaskOutput | None = None
    error: str | None = None
    parent_context: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    started_at: datetime | None = None
    finished_at: datetime | None = None
