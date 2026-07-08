"""Phase 4 domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory,
    CoveragePlanStatus,
    CoveragePriority,
    CoverageVersionStatus,
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)


class DomainDiagnostic(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    object_type: str
    object_id: str | None = None
    field_path: str | None = None
    message: str


class ResearchScope(BaseModel):
    time_range: str | None = None
    geographic_scope: list[str] = Field(default_factory=list)
    target_entities: list[str] = Field(default_factory=list)
    included_topics: list[str] = Field(default_factory=list)
    depth: Literal["overview", "standard", "deep"] = "standard"


class KeyResearchQuestion(BaseModel):
    key: str = Field(min_length=1)
    question: str = Field(min_length=1)
    priority: CoveragePriority
    rationale: str | None = None


class ResearchConstraints(BaseModel):
    languages: list[str] = Field(default_factory=list)
    publication_date_from: str | None = None
    publication_date_to: str | None = None
    excluded_domains: list[str] = Field(default_factory=list)
    methodological_constraints: list[str] = Field(default_factory=list)


class SourcePolicy(BaseModel):
    preferred_source_families: list[str] = Field(default_factory=list)
    required_source_families: list[str] = Field(default_factory=list)
    allowed_source_families: list[str] = Field(default_factory=list)
    excluded_source_families: list[str] = Field(default_factory=list)
    preferred_languages: list[str] = Field(default_factory=list)
    recency_requirement: str | None = None
    allow_workspace_sources: bool = True
    allow_external_search: bool = True


class OutputRequirements(BaseModel):
    language: str = "zh-CN"
    format: str = "markdown"
    target_length: str | None = None
    required_sections: list[str] = Field(default_factory=list)
    include_comparison_table: bool = False
    include_timeline: bool = False
    include_limitations: bool = True
    include_recommendations: bool = False
    citation_style: str | None = None


class PlanClarification(BaseModel):
    key: str = Field(min_length=1)
    question: str = Field(min_length=1)
    field_path: str = Field(min_length=1)
    status: Literal["open", "resolved"] = "open"
    resolution: str | None = None


class ResearchPlanContent(BaseModel):
    title: str = Field(min_length=1)
    research_question: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    background: str | None = None
    scope: ResearchScope = Field(default_factory=ResearchScope)
    exclusions: list[str] = Field(default_factory=list)
    key_questions: list[KeyResearchQuestion]
    constraints: ResearchConstraints = Field(default_factory=ResearchConstraints)
    source_policy: SourcePolicy = Field(default_factory=SourcePolicy)
    output_requirements: OutputRequirements = Field(default_factory=OutputRequirements)
    assumptions: list[str] = Field(default_factory=list)
    clarifications: list[PlanClarification] = Field(default_factory=list)
    user_notes: str | None = None


class ResearchPlan(BaseModel):
    research_plan_id: str
    workspace_id: str
    title: str
    status: ResearchPlanStatus
    latest_version_id: str | None = None
    current_confirmed_version_id: str | None = None
    latest_version_number: int = 0
    created_at: datetime
    updated_at: datetime


class ResearchPlanVersion(BaseModel):
    plan_version_id: str
    research_plan_id: str
    workspace_id: str
    version_number: int = Field(ge=1)
    status: PlanVersionStatus
    content: ResearchPlanContent
    content_hash: str
    based_on_version_id: str | None = None
    created_from_message_id: str | None = None
    generation_method: GenerationMethod
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None = None


class CoverageItem(BaseModel):
    coverage_item_id: str
    item_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    rationale: str | None = None
    category: CoverageCategory
    priority: CoveragePriority
    acceptance_criteria: list[str]
    required_source_families: list[str] = Field(default_factory=list)
    minimum_evidence_count: int = Field(default=1, ge=1)
    dependencies: list[str] = Field(default_factory=list)
    related_key_question_keys: list[str] = Field(default_factory=list)
    expected_output: str | None = None
    notes: str | None = None
    display_order: int = Field(ge=0)


class CoveragePlan(BaseModel):
    coverage_plan_id: str
    workspace_id: str
    research_plan_id: str
    status: CoveragePlanStatus
    latest_version_id: str | None = None
    current_confirmed_version_id: str | None = None
    latest_version_number: int = 0
    created_at: datetime
    updated_at: datetime


class CoveragePlanVersion(BaseModel):
    coverage_version_id: str
    coverage_plan_id: str
    workspace_id: str
    research_plan_id: str
    plan_version_id: str
    version_number: int = Field(ge=1)
    status: CoverageVersionStatus
    items: list[CoverageItem]
    content_hash: str
    based_on_version_id: str | None = None
    generation_method: GenerationMethod
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None = None


class SourcePolicySnapshot(BaseModel):
    retrieval_mode: Literal[
        "workspace_only",
        "hybrid",
        "external_allowed",
        "web_for_gaps",
    ] = "hybrid"
    policy_name: str | None = None
    allow_external_search: bool = True
    allow_workspace_sources: bool = True
    preferred_source_families: list[str] = Field(default_factory=list)
    required_source_families: list[str] = Field(default_factory=list)
    allowed_source_families: list[str] = Field(default_factory=list)
    excluded_source_families: list[str] = Field(default_factory=list)
    min_source_constraint_score: float | None = None
    fallback_policy: dict[str, Any] = Field(default_factory=dict)
    preferred_languages: list[str] = Field(default_factory=list)
    recency_requirement: str | None = None


class SourceScopeItem(BaseModel):
    workspace_source_id: str
    document_id: str
    source_type: str
    source_title: str | None = None


class SourceScopeSnapshot(BaseModel):
    mode: Literal["all_ready", "explicit"]
    sources: list[SourceScopeItem]


class CompileDiagnostic(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    object_type: str
    object_id: str
    field_path: str | None = None
    message: str


class ResearchInputSnapshot(BaseModel):
    snapshot_id: str
    schema_version: Literal["1.0"]
    compiler_version: str
    workspace_id: str
    research_plan_id: str
    plan_version_id: str
    plan_content_hash: str
    coverage_plan_id: str
    coverage_version_id: str
    coverage_content_hash: str
    settings_version_id: str
    source_scope: SourceScopeSnapshot
    source_policy: SourcePolicySnapshot = Field(default_factory=SourcePolicySnapshot)
    research_brief_override: str
    coverage_plan_override: dict[str, Any]
    coverage_dependency_order: list[str]
    compile_diagnostics: list[CompileDiagnostic]
    checksum: str
    created_at: datetime


class CoverageDependencyResult(BaseModel):
    ordered_item_keys: list[str]
    diagnostics: list[DomainDiagnostic]


class CoverageValidationResult(BaseModel):
    diagnostics: list[DomainDiagnostic]
    dependency_result: CoverageDependencyResult
