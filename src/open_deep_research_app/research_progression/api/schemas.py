"""Phase 6 API request/response schemas for research progression."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from open_deep_research_app.research_progression.domain.models import (
    ReportFollowupContext,
    ReportVersion,
    ResearchRunLineage,
    ResearchRunRelation,
    VerificationFinding,
    VerificationRun,
)


class LineageResponse(BaseModel):
    root_run_id: str
    parent_run_id: str
    child_run_ids: list[str]
    lineage_depth: int

    @classmethod
    def from_domain(cls, lineage: ResearchRunLineage) -> LineageResponse:
        return cls(
            root_run_id=lineage.root_run_id,
            parent_run_id=lineage.parent_run_id,
            child_run_ids=lineage.child_run_ids,
            lineage_depth=lineage.lineage_depth,
        )


class RerunOptionsResponse(BaseModel):
    research_run_id: str
    is_root: bool
    can_coverage_rerun: bool
    can_task_rerun: bool
    available_coverage_ids: list[str]
    available_task_ids: list[str]
    child_count: int = 0
    child_run_ids: list[str] = []


class CoverageRerunRequest(BaseModel):
    target_coverage_ids: list[str] = Field(min_length=1)
    reason: str | None = None


class CoverageRerunResponse(BaseModel):
    child_run_id: str
    child_snapshot_id: str
    child_attempt_id: str
    derivation_id: str
    target_coverage_ids: list[str]


class TaskRerunRequest(BaseModel):
    source_task_ids: list[str] = Field(min_length=1)
    reason: str | None = None


class TaskRerunResponse(BaseModel):
    child_run_id: str
    child_snapshot_id: str
    child_attempt_id: str
    derivation_id: str
    source_task_ids: list[str]


class ChildRunResponse(BaseModel):
    child_run_id: str
    parent_run_id: str
    root_run_id: str
    relation_type: str
    target_coverage_ids: list[str]
    source_task_ids: list[str]
    rerun_reason: str | None = None
    created_at: datetime

    @classmethod
    def from_domain(cls, rel: ResearchRunRelation) -> ChildRunResponse:
        import json

        return cls(
            child_run_id=rel.child_run_id,
            parent_run_id=rel.parent_run_id,
            root_run_id=rel.root_run_id,
            relation_type=rel.relation_type.value,
            target_coverage_ids=json.loads(rel.target_coverage_ids_json),
            source_task_ids=json.loads(rel.source_task_ids_json),
            rerun_reason=rel.rerun_reason,
            created_at=rel.created_at,
        )


class ReportVersionRequest(BaseModel):
    result_set_run_ids: list[str] = Field(min_length=1)
    parent_report_version_id: str | None = None


class ReportVersionResponse(BaseModel):
    report_version_id: str
    workspace_id: str
    root_run_id: str
    version_number: int
    parent_report_version_id: str | None = None
    status: str
    source_set_checksum: str
    report_checksum: str | None = None
    final_report_artifact_id: str | None = None
    composite_coverage_artifact_id: str | None = None
    evidence_index_artifact_id: str | None = None
    citation_map_artifact_id: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None

    @classmethod
    def from_domain(cls, rv: ReportVersion) -> ReportVersionResponse:
        return cls(
            report_version_id=rv.report_version_id,
            workspace_id=rv.workspace_id,
            root_run_id=rv.root_run_id,
            version_number=rv.version_number,
            parent_report_version_id=rv.parent_report_version_id,
            status=rv.status.value,
            source_set_checksum=rv.source_set_checksum,
            report_checksum=rv.report_checksum,
            final_report_artifact_id=rv.final_report_artifact_id,
            composite_coverage_artifact_id=rv.composite_coverage_artifact_id,
            evidence_index_artifact_id=rv.evidence_index_artifact_id,
            citation_map_artifact_id=rv.citation_map_artifact_id,
            created_at=rv.created_at,
            updated_at=rv.updated_at,
            completed_at=rv.completed_at,
        )


class ReportVersionListResponse(BaseModel):
    versions: list[ReportVersionResponse]


class ReportContentResponse(BaseModel):
    report_version_id: str
    content_text: str | None = None
    file_path: str | None = None
    report_checksum: str | None = None


class CoverageCompositeResponse(BaseModel):
    root_run_id: str
    report_version_id: str
    items: list[dict]
    dependency_graph: dict
    coverage_summary: dict


class EvidenceCompositeResponse(BaseModel):
    root_run_id: str
    report_version_id: str
    total_entries: int
    entries: list[dict]


class FollowupContextRequest(BaseModel):
    conversation_id: str = Field(min_length=1)
    scope_mode: str = "strict_report"
    allow_workspace_latest: bool = False
    allow_external_search: bool = False


class FollowupContextResponse(BaseModel):
    followup_context_id: str
    workspace_id: str
    conversation_id: str
    report_version_id: str
    scope_checksum: str
    scope_mode: str
    scope_manifest_json: str | None = None
    allow_workspace_latest: bool
    allow_external_search: bool
    status: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, ctx: ReportFollowupContext) -> FollowupContextResponse:
        return cls(
            followup_context_id=ctx.followup_context_id,
            workspace_id=ctx.workspace_id,
            conversation_id=ctx.conversation_id,
            report_version_id=ctx.report_version_id,
            scope_checksum=ctx.scope_checksum,
            scope_mode=ctx.scope_mode,
            scope_manifest_json=ctx.scope_manifest_json,
            allow_workspace_latest=ctx.allow_workspace_latest,
            allow_external_search=ctx.allow_external_search,
            status=ctx.status.value,
            created_at=ctx.created_at,
            updated_at=ctx.updated_at,
        )


class VerificationRequest(BaseModel):
    verifier_mode: str = "deterministic_lite"
    verifier_version: str = "1.0"


class VerificationRunResponse(BaseModel):
    verification_run_id: str
    workspace_id: str
    report_version_id: str
    status: str
    verifier_mode: str
    verifier_version: str
    source_contract_version: str
    input_checksum: str
    summary_json: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

    @classmethod
    def from_domain(cls, vr: VerificationRun) -> VerificationRunResponse:
        return cls(
            verification_run_id=vr.verification_run_id,
            workspace_id=vr.workspace_id,
            report_version_id=vr.report_version_id,
            status=vr.status.value,
            verifier_mode=vr.verifier_mode.value,
            verifier_version=vr.verifier_version,
            source_contract_version=vr.source_contract_version,
            input_checksum=vr.input_checksum,
            summary_json=vr.summary_json,
            created_at=vr.created_at,
            updated_at=vr.updated_at,
            started_at=vr.started_at,
            completed_at=vr.completed_at,
        )


class VerificationListResponse(BaseModel):
    runs: list[VerificationRunResponse]


class FindingResponse(BaseModel):
    finding_id: str
    verification_run_id: str
    finding_type: str
    severity: str
    subject_type: str
    subject_ref: str
    message: str
    confidence: float
    coverage_ids: list[str]
    citation_refs: list[str]
    evidence_refs: list[dict]
    suggested_action: dict | None = None
    metadata: dict | None = None
    created_at: datetime

    @classmethod
    def from_domain(cls, f: VerificationFinding) -> FindingResponse:
        import json

        return cls(
            finding_id=f.finding_id,
            verification_run_id=f.verification_run_id,
            finding_type=f.finding_type.value,
            severity=f.severity.value,
            subject_type=f.subject_type,
            subject_ref=f.subject_ref,
            message=f.message,
            confidence=f.confidence,
            coverage_ids=json.loads(f.coverage_ids_json),
            citation_refs=json.loads(f.citation_refs_json),
            evidence_refs=json.loads(f.evidence_refs_json),
            suggested_action=json.loads(f.suggested_action_json) if f.suggested_action_json else None,
            metadata=json.loads(f.metadata_json) if f.metadata_json else None,
            created_at=f.created_at,
        )


class FindingsListResponse(BaseModel):
    findings: list[FindingResponse]
    total_count: int
