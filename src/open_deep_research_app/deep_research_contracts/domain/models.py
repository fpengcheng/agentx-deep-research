"""Domain models for app-level AgentX deep research contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from open_deep_research_app.deep_research_contracts.domain.enums import (
    ArtifactContractStatus,
    BaselineSnapshotStatus,
)


@dataclass(frozen=True)
class ResearchArtifactContract:
    artifact_contract_id: str
    workspace_id: str
    research_run_id: str
    attempt_id: str | None
    report_version_id: str | None
    depth: str
    rag_profile: str
    red_blue_mode: str
    contract_version: str
    status: ArtifactContractStatus
    required_artifacts: list[dict[str, Any]]
    optional_artifacts: list[dict[str, Any]]
    artifact_results: dict[str, Any]
    warnings: list[str]
    failures: list[str]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReportBaselineSnapshot:
    baseline_snapshot_id: str
    workspace_id: str
    report_version_id: str
    root_run_id: str
    source_set_checksum: str
    baseline_status: BaselineSnapshotStatus
    baseline_schema_version: str
    canonical_effective_config: dict[str, Any]
    resolved_model_matrix: dict[str, Any]
    source_summary: dict[str, Any]
    evidence_summary: dict[str, Any]
    claim_summary: dict[str, Any]
    citation_summary: dict[str, Any]
    coverage_summary: dict[str, Any]
    verifier_summary: dict[str, Any]
    artifact_contract: dict[str, Any]
    run_source_ids: list[str]
    candidate_source_ids: list[str]
    document_ids: list[str]
    chunk_ids: list[str]
    claim_ids: list[str]
    citation_keys: list[str]
    coverage_item_ids: list[str]
    audit_artifact_keys: list[str]
    warnings: list[str]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReportClaimGraphItem:
    graph_item_id: str
    workspace_id: str
    report_version_id: str
    root_run_id: str
    claim_id: str
    claim_text: str
    claim_kind: str | None
    report_section_id: str | None
    report_section_title: str | None
    report_anchor: str | None
    coverage_ids: list[str]
    task_ids: list[str]
    citation_keys: list[str]
    supporting_chunk_ids: list[str]
    contradicting_chunk_ids: list[str]
    insufficient_chunk_ids: list[str]
    supporting_run_source_ids: list[str]
    contradicting_run_source_ids: list[str]
    source_refs: list[dict[str, Any]]
    support_status: str
    support_score: float | None
    verifier_status: str
    verifier_mode: str | None
    risk_level: str | None
    confidence: str | None
    resolution_status: str
    resolution_source: str
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReportCitationGraphItem:
    citation_graph_item_id: str
    workspace_id: str
    report_version_id: str
    root_run_id: str
    citation_key: str
    marker: str | None
    report_anchor: str | None
    claim_ids: list[str]
    chunk_ids: list[str]
    document_ids: list[str]
    run_source_ids: list[str]
    source_refs: list[dict[str, Any]]
    citation_safe: bool
    verified: bool
    resolution_status: str
    resolution_source: str
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SourceLifecycleEvent:
    event_id: str
    workspace_id: str
    research_run_id: str
    attempt_id: str | None
    candidate_source_id: str | None
    run_source_id: str | None
    event_stage: str
    event_type: str
    event_status: str
    source_origin: str | None
    source_family: str | None
    provider: str | None
    query: str | None
    url: str | None
    canonical_url: str | None
    domain: str | None
    title: str | None
    document_id: str | None
    chunk_id: str | None
    claim_id: str | None
    citation_key: str | None
    task_id: str | None
    coverage_ids: list[str]
    reason_code: str | None
    message: str | None
    payload: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class RepairMergeSummary:
    repair_summary_id: str
    workspace_id: str
    root_run_id: str
    parent_run_id: str
    child_run_id: str
    relation_type: str
    target_coverage_ids: list[str]
    source_task_ids: list[str]
    repair_reason: str | None
    child_status: str
    source_delta: dict[str, Any]
    evidence_delta: dict[str, Any]
    coverage_delta: dict[str, Any]
    claim_delta: dict[str, Any]
    citation_delta: dict[str, Any]
    report_staleness_status: str
    verifier_rerun_recommended: bool
    warnings: list[str]
    created_at: datetime
    updated_at: datetime
