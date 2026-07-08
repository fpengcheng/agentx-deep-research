"""Phase 4 API request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from open_deep_research_app.research_control.domain.models import (
    CompileDiagnostic,
    CoverageItem,
    CoveragePlan,
    CoveragePlanVersion,
    ResearchInputSnapshot,
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
)


class GeneratePlanDraftRequest(BaseModel):
    research_question: str = Field(min_length=1)
    conversation_id: str | None = None
    source_message_id: str | None = None
    context_refs: list[dict[str, Any]] = Field(default_factory=list)
    user_constraints: str | None = None


class GeneratePlanDraftResponse(BaseModel):
    content: ResearchPlanContent
    generation: dict[str, Any]


class CreatePlanRequest(BaseModel):
    content: ResearchPlanContent
    generation_method: str = "manual"
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    created_from_message_id: str | None = None


class UpdateDraftRequest(BaseModel):
    expected_content_hash: str
    content: ResearchPlanContent


class ConfirmRequest(BaseModel):
    expected_content_hash: str


class PlanVersionResponse(BaseModel):
    plan_version_id: str
    research_plan_id: str
    workspace_id: str
    version_number: int
    status: str
    content: ResearchPlanContent
    content_hash: str
    based_on_version_id: str | None = None
    created_from_message_id: str | None = None
    generation_method: str
    generation_metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None = None

    @classmethod
    def from_domain(cls, v: ResearchPlanVersion) -> PlanVersionResponse:
        return cls(
            plan_version_id=v.plan_version_id,
            research_plan_id=v.research_plan_id,
            workspace_id=v.workspace_id,
            version_number=v.version_number,
            status=v.status.value,
            content=v.content,
            content_hash=v.content_hash,
            based_on_version_id=v.based_on_version_id,
            created_from_message_id=v.created_from_message_id,
            generation_method=v.generation_method.value,
            generation_metadata=v.generation_metadata,
            created_at=v.created_at,
            updated_at=v.updated_at,
            confirmed_at=v.confirmed_at,
        )


class PlanResponse(BaseModel):
    research_plan_id: str
    workspace_id: str
    title: str
    status: str
    latest_version_id: str | None = None
    current_confirmed_version_id: str | None = None
    latest_version_number: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, p: ResearchPlan) -> PlanResponse:
        return cls(
            research_plan_id=p.research_plan_id,
            workspace_id=p.workspace_id,
            title=p.title,
            status=p.status.value,
            latest_version_id=p.latest_version_id,
            current_confirmed_version_id=p.current_confirmed_version_id,
            latest_version_number=p.latest_version_number,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )


class GenerateCoverageDraftRequest(BaseModel):
    plan_version_id: str


class GenerateCoverageDraftResponse(BaseModel):
    items: list[dict[str, Any]]
    generation: dict[str, Any]


class CreateCoverageRequest(BaseModel):
    plan_version_id: str
    items: list[dict[str, Any]]


class CoverageUpdateRequest(BaseModel):
    expected_content_hash: str
    items: list[dict[str, Any]]


class CoverageItemResponse(BaseModel):
    coverage_item_id: str
    item_key: str
    title: str
    description: str
    rationale: str | None = None
    category: str
    priority: str
    acceptance_criteria: list[str]
    required_source_families: list[str]
    minimum_evidence_count: int
    dependencies: list[str]
    related_key_question_keys: list[str]
    expected_output: str | None = None
    notes: str | None = None
    display_order: int

    @classmethod
    def from_domain(cls, item: CoverageItem) -> CoverageItemResponse:
        return cls(
            coverage_item_id=item.coverage_item_id,
            item_key=item.item_key,
            title=item.title,
            description=item.description,
            rationale=item.rationale,
            category=item.category.value,
            priority=item.priority.value,
            acceptance_criteria=item.acceptance_criteria,
            required_source_families=item.required_source_families,
            minimum_evidence_count=item.minimum_evidence_count,
            dependencies=item.dependencies,
            related_key_question_keys=item.related_key_question_keys,
            expected_output=item.expected_output,
            notes=item.notes,
            display_order=item.display_order,
        )


class CoverageVersionResponse(BaseModel):
    coverage_version_id: str
    coverage_plan_id: str
    workspace_id: str
    research_plan_id: str
    plan_version_id: str
    version_number: int
    status: str
    items: list[CoverageItemResponse]
    content_hash: str
    based_on_version_id: str | None = None
    generation_method: str
    generation_metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None = None

    @classmethod
    def from_domain(cls, v: CoveragePlanVersion) -> CoverageVersionResponse:
        return cls(
            coverage_version_id=v.coverage_version_id,
            coverage_plan_id=v.coverage_plan_id,
            workspace_id=v.workspace_id,
            research_plan_id=v.research_plan_id,
            plan_version_id=v.plan_version_id,
            version_number=v.version_number,
            status=v.status.value,
            items=[CoverageItemResponse.from_domain(i) for i in v.items],
            content_hash=v.content_hash,
            based_on_version_id=v.based_on_version_id,
            generation_method=v.generation_method.value,
            generation_metadata=v.generation_metadata,
            created_at=v.created_at,
            updated_at=v.updated_at,
            confirmed_at=v.confirmed_at,
        )


class CoveragePlanResponse(BaseModel):
    coverage_plan_id: str
    workspace_id: str
    research_plan_id: str
    status: str
    latest_version_id: str | None = None
    current_confirmed_version_id: str | None = None
    latest_version_number: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, p: CoveragePlan) -> CoveragePlanResponse:
        return cls(
            coverage_plan_id=p.coverage_plan_id,
            workspace_id=p.workspace_id,
            research_plan_id=p.research_plan_id,
            status=p.status.value,
            latest_version_id=p.latest_version_id,
            current_confirmed_version_id=p.current_confirmed_version_id,
            latest_version_number=p.latest_version_number,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )


class CompileRequest(BaseModel):
    plan_version_id: str
    coverage_version_id: str
    settings_version_id: str
    source_scope_mode: str = "all_ready"
    explicit_source_ids: list[str] | None = None


class CompileDiagnosticResponse(BaseModel):
    code: str
    severity: str
    object_type: str
    object_id: str
    field_path: str | None = None
    message: str

    @classmethod
    def from_domain(cls, d: CompileDiagnostic) -> CompileDiagnosticResponse:
        return cls(
            code=d.code,
            severity=d.severity,
            object_type=d.object_type,
            object_id=d.object_id,
            field_path=d.field_path,
            message=d.message,
        )


class SourceScopeSnapshotResponse(BaseModel):
    mode: str
    sources: list[dict[str, Any]]


class SnapshotResponse(BaseModel):
    snapshot_id: str
    schema_version: str
    compiler_version: str
    workspace_id: str
    research_plan_id: str
    plan_version_id: str
    plan_content_hash: str
    coverage_plan_id: str
    coverage_version_id: str
    coverage_content_hash: str
    settings_version_id: str
    source_scope: SourceScopeSnapshotResponse
    research_brief_override: str
    coverage_plan_override: dict[str, Any]
    coverage_dependency_order: list[str]
    compile_diagnostics: list[CompileDiagnosticResponse]
    checksum: str
    created_at: datetime

    @classmethod
    def from_domain(cls, s: ResearchInputSnapshot) -> SnapshotResponse:
        return cls(
            snapshot_id=s.snapshot_id,
            schema_version=s.schema_version,
            compiler_version=s.compiler_version,
            workspace_id=s.workspace_id,
            research_plan_id=s.research_plan_id,
            plan_version_id=s.plan_version_id,
            plan_content_hash=s.plan_content_hash,
            coverage_plan_id=s.coverage_plan_id,
            coverage_version_id=s.coverage_version_id,
            coverage_content_hash=s.coverage_content_hash,
            settings_version_id=s.settings_version_id,
            source_scope=SourceScopeSnapshotResponse(
                mode=s.source_scope.mode,
                sources=[
                    si.model_dump(mode="json") for si in s.source_scope.sources
                ],
            ),
            research_brief_override=s.research_brief_override,
            coverage_plan_override=s.coverage_plan_override,
            coverage_dependency_order=s.coverage_dependency_order,
            compile_diagnostics=[
                CompileDiagnosticResponse.from_domain(d)
                for d in s.compile_diagnostics
            ],
            checksum=s.checksum,
            created_at=s.created_at,
        )
