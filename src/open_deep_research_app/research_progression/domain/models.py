"""Phase 6 domain models for research progression."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from open_deep_research_app.research_progression.domain.enums import (
    FindingSeverity,
    FollowupContextStatus,
    ReportVersionStatus,
    ResearchRunRelationType,
    SnapshotDerivationType,
    SourceRole,
    VerificationFindingType,
    VerificationRunStatus,
    VerifierMode,
)

SOURCE_FAMILY_CANONICAL: dict[str, str] = {
    "local_file": "local",
    "workspace": "local",
    "workspace_file": "local",
}


def normalize_source_family(raw: str) -> str:
    return SOURCE_FAMILY_CANONICAL.get(raw, raw)


class GlobalEvidenceRef(BaseModel):
    research_run_id: str
    attempt_id: str
    evidence_id: str


class ResearchRunRelation(BaseModel):
    root_run_id: str
    parent_run_id: str
    child_run_id: str
    relation_type: ResearchRunRelationType
    target_coverage_ids_json: str = "[]"
    source_task_ids_json: str = "[]"
    rerun_reason: str | None = None
    created_at: datetime


class ResearchRunLineage(BaseModel):
    root_run_id: str
    parent_run_id: str
    child_run_ids: list[str] = Field(default_factory=list)
    lineage_depth: int = 0


class TargetedCoverageRequest(BaseModel):
    research_run_id: str
    target_coverage_ids: list[str] = Field(min_length=1)
    reason: str | None = None


class TargetedTaskRequest(BaseModel):
    research_run_id: str
    source_task_ids: list[str] = Field(min_length=1)
    reason: str | None = None


class ResearchResultSet(BaseModel):
    root_run_id: str
    source_set_checksum: str
    runs: list[str] = Field(default_factory=list)
    source_roles: dict[str, SourceRole] = Field(default_factory=dict)


class ResearchResultSource(BaseModel):
    research_run_id: str
    attempt_id: str
    source_role: SourceRole
    selection_order: int = 0
    include_evidence: bool = True
    include_trace: bool = False


class SnapshotDerivation(BaseModel):
    derivation_id: str
    source_run_id: str
    parent_snapshot_id: str
    child_snapshot_id: str
    derivation_type: SnapshotDerivationType
    target_coverage_ids_json: str = "[]"
    included_coverage_ids_json: str = "[]"
    dependency_closure_json: str = "[]"
    source_task_ids_json: str = "[]"
    task_seed_json: str = "{}"
    parent_state_summary_json: str = "{}"
    created_at: datetime


class ReportVersion(BaseModel):
    report_version_id: str
    workspace_id: str
    root_run_id: str
    version_number: int = Field(ge=1)
    parent_report_version_id: str | None = None
    status: ReportVersionStatus = ReportVersionStatus.queued
    source_set_checksum: str
    report_checksum: str | None = None
    final_report_artifact_id: str | None = None
    composite_coverage_artifact_id: str | None = None
    evidence_index_artifact_id: str | None = None
    citation_map_artifact_id: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class ReportVersionSource(BaseModel):
    report_version_source_id: str
    report_version_id: str
    research_run_id: str
    attempt_id: str
    source_role: SourceRole
    selection_order: int = 0
    include_evidence: bool = True
    include_trace: bool = False
    created_at: datetime


class ReportVersionArtifact(BaseModel):
    artifact_id: str
    report_version_id: str
    artifact_type: str
    schema_version: str = "1.0"
    content_json: str | None = None
    content_text: str | None = None
    file_path: str | None = None
    checksum: str | None = None
    metadata_json: str | None = None
    created_at: datetime


class ReportFollowupContext(BaseModel):
    followup_context_id: str
    workspace_id: str
    conversation_id: str
    report_version_id: str
    scope_checksum: str
    scope_mode: str = "strict_report"
    scope_manifest_json: str | None = None
    allow_workspace_latest: bool = False
    allow_external_search: bool = False
    status: FollowupContextStatus = FollowupContextStatus.active
    created_at: datetime
    updated_at: datetime


class VerificationRun(BaseModel):
    verification_run_id: str
    workspace_id: str
    report_version_id: str
    status: VerificationRunStatus = VerificationRunStatus.queued
    verifier_mode: VerifierMode
    verifier_version: str
    source_contract_version: str
    input_checksum: str
    summary_json: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class VerificationFinding(BaseModel):
    finding_id: str
    verification_run_id: str
    finding_type: VerificationFindingType
    severity: FindingSeverity
    subject_type: str
    subject_ref: str
    message: str
    confidence: float = Field(ge=0.0, le=1.0)
    coverage_ids_json: str = "[]"
    citation_refs_json: str = "[]"
    evidence_refs_json: str = "[]"
    suggested_action_json: str | None = None
    metadata_json: str | None = None
    created_at: datetime


class CompositeCoverageItem(BaseModel):
    coverage_item_id: str
    item_key: str
    title: str
    description: str
    category: str
    priority: str
    status: str = "pending"
    evidence_count: int = 0
    source_run_ids: list[str] = Field(default_factory=list)
    parent_item_keys: list[str] = Field(default_factory=list)


class CompositeCoverageTrace(BaseModel):
    root_run_id: str
    report_version_id: str
    composite_coverage_artifact_id: str | None = None
    items: list[CompositeCoverageItem] = Field(default_factory=list)
    dependency_graph: dict[str, Any] = Field(default_factory=dict)
    coverage_summary: dict[str, Any] = Field(default_factory=dict)


class CompositeEvidenceEntry(BaseModel):
    evidence_id: str
    source_run_id: str
    attempt_id: str
    chunk_id: str
    document_id: str
    text_snapshot: str
    score: float = 0.0
    citation_index: int | None = None
    coverage_item_keys: list[str] = Field(default_factory=list)


class CompositeEvidenceIndex(BaseModel):
    root_run_id: str
    report_version_id: str
    evidence_index_artifact_id: str | None = None
    entries: list[CompositeEvidenceEntry] = Field(default_factory=list)
    canonical_id_map: dict[str, str] = Field(default_factory=dict)
