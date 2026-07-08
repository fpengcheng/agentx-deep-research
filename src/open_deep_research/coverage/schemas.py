"""Schemas for coverage-driven research planning and tracing."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class CoveragePriority(str, Enum):
    """Priority labels for user-requirement coverage items."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CoverageStatus(str, Enum):
    """Coverage status after research execution and evidence review."""

    PENDING = "pending"
    COVERED = "covered"
    WEAK = "weak"
    MISSING = "missing"
    CONTRADICTED = "contradicted"


class CoverageItem(BaseModel):
    """One explicit requirement or dimension that the final report must address."""

    coverage_id: str = Field(description="Stable id, for example COV_001.")
    semantic_key: str | None = None
    title: str | None = None
    description: str = Field(description="What user requirement this item covers.")
    category: str = Field(description="Coverage category such as methodology or risk.")
    priority: CoveragePriority = Field(default=CoveragePriority.MEDIUM)
    control_priority: str | None = None
    is_required: bool = False
    rationale: str | None = None
    expected_evidence_type: str = Field(
        description="The evidence type expected to support this item."
    )
    required_source_families: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    minimum_evidence_count: int | None = None
    assigned_task_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    related_key_question_keys: list[str] = Field(default_factory=list)
    expected_output: str | None = None
    display_order: int | None = None
    status: CoverageStatus = Field(default=CoverageStatus.PENDING)
    gap_reason: str | None = None
    report_section: str | None = None


class CoveragePlan(BaseModel):
    """Structured coverage plan generated from the research brief."""

    plan_id: str
    research_brief: str
    planning_rationale: str
    coverage_items: list[CoverageItem] = Field(min_length=1)


class CoverageTraceItem(BaseModel):
    """Post-research coverage status with task and evidence links."""

    coverage_id: str
    description: str
    category: str
    priority: str
    status: str
    assigned_task_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    source_families: list[str] = Field(default_factory=list)
    evidence_quality: str = "none"
    gap_reason: str | None = None
    recommended_action: str | None = None


class CoverageTrace(BaseModel):
    """Coverage trace artifact consumed by writer and verifier stages."""

    plan_id: str
    total_items: int
    covered_items: int
    weak_items: int
    missing_items: int
    contradicted_items: int
    high_priority_gaps: list[str] = Field(default_factory=list)
    items: list[CoverageTraceItem] = Field(default_factory=list)
