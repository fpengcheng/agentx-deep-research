"""UI Read Model schemas — frontend-friendly aggregation views."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Shared primitives
# ---------------------------------------------------------------------------

class WorkspaceSummary(BaseModel):
    workspace_id: str
    title: str
    slug: str
    status: str
    created_at: datetime
    updated_at: datetime


class SourceSummary(BaseModel):
    total: int
    active: int
    ready: int
    total_chunks: int


class ConversationSummary(BaseModel):
    total: int
    active: int


class ResearchSummary(BaseModel):
    total_runs: int
    completed: int
    running: int
    failed: int
    queued: int


class ReportSummary(BaseModel):
    total: int
    completed: int
    failed: int
    latest_report_id: str | None = None


class VerificationSummary(BaseModel):
    total: int
    completed: int
    errors: int
    warnings: int


class ActiveJobView(BaseModel):
    job_type: str  # "ingestion" | "research_run" | "report_version" | "verification"
    job_id: str
    status: str
    title: str
    created_at: datetime


class HistoryTimelineItem(BaseModel):
    item_id: str
    item_type: Literal[
        "source",
        "ingestion_job",
        "conversation",
        "qa_run",
        "research_session",
        "research_plan",
        "coverage",
        "research_run",
        "research_task",
        "report_version",
        "verification_run",
        "followup",
        "rerun",
    ]
    title: str
    status: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    target_url: str
    parent_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

class WorkspaceDashboardView(BaseModel):
    workspace: WorkspaceSummary
    source_summary: SourceSummary
    conversation_summary: ConversationSummary
    research_summary: ResearchSummary
    report_summary: ReportSummary
    verification_summary: VerificationSummary
    active_jobs: list[ActiveJobView]
    recent_activity: list[HistoryTimelineItem]


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

class WorkspaceHistoryView(BaseModel):
    items: list[HistoryTimelineItem]
    total: int
    cursor: str | None = None


# ---------------------------------------------------------------------------
# Research Run
# ---------------------------------------------------------------------------

class ResearchRunSummary(BaseModel):
    research_run_id: str
    status: str
    outcome: str | None = None
    current_attempt_number: int = 1
    snapshot_id: str
    research_session_id: str | None = None
    research_session_question: str | None = None
    created_at: datetime


class ResearchAttemptSummary(BaseModel):
    attempt_id: str
    attempt_number: int
    status: str
    started_at: str | None = None
    finished_at: str | None = None
    evidence_store_path: str | None = None


class CoverageTraceItemView(BaseModel):
    coverage_item_id: str
    item_key: str
    title: str
    status: str
    evidence_count: int


class TaskTraceItemView(BaseModel):
    task_id: str
    status: str
    coverage_ids: list[str] = Field(default_factory=list)


class EvidenceSummary(BaseModel):
    total: int
    external: int
    providers: dict[str, int] = Field(default_factory=dict)


class VerificationSummaryView(BaseModel):
    status: str | None = None
    red_blue_mode: str | None = None
    total_claims: int = 0
    bound_claims: int = 0
    unsupported_claims: int = 0
    unsupported_claim_rate: float | None = None
    claim_support_count: int = 0
    claim_retrieval_event_count: int = 0
    max_chunk_chars: int | None = None
    binding_method_counts: dict[str, int] = Field(default_factory=dict)
    support_label_counts: dict[str, int] = Field(default_factory=dict)
    embedding_provider_counts: dict[str, int] = Field(default_factory=dict)
    mock_embedding_count: int = 0
    latency_seconds: float | None = None


class RunSourceSummary(BaseModel):
    total: int = 0
    external: int = 0
    workspace: int = 0
    cited: int = 0
    fulltext: int = 0
    snippet: int = 0
    verified: int = 0


class RunSourceItemView(BaseModel):
    run_source_id: str
    document_id: str | None = None
    source_origin: str
    source_family: str | None = None
    url: str | None = None
    canonical_url: str | None = None
    title: str | None = None
    domain: str | None = None
    provider: str | None = None
    fetch_status: str = "unknown"
    parse_status: str = "unknown"
    chunk_count: int = 0
    evidence_count: int = 0
    citation_count: int = 0
    task_ids: list[str] = Field(default_factory=list)
    coverage_ids: list[str] = Field(default_factory=list)
    quality_score: float | None = None
    credibility_score: float | None = None
    freshness_score: float | None = None
    citation_safe: bool = False
    verified: bool = False
    verified_claim_ids: list[str] = Field(default_factory=list)
    verified_chunk_ids: list[str] = Field(default_factory=list)
    trust_score: float | None = None
    promotion_status: str = "not_promoted"
    text_preview: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceMapSourceRefView(BaseModel):
    run_source_id: str | None = None
    title: str | None = None
    domain: str | None = None
    url: str | None = None
    source_origin: str = "unknown"
    source_family: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    evidence_count: int = 0
    citation_count: int = 0
    support_label: str | None = None
    support_score: float | None = None
    rationale: str | None = None
    binding_method: str | None = None
    verified: bool = False


class ClaimEvidenceMapItemView(BaseModel):
    claim_id: str
    claim_text: str
    support_set_id: str | None = None
    claim_type: str | None = None
    support_status: str | None = None
    action: str | None = None
    risk_level: str | None = None
    confidence: str | None = None
    coverage_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    primary_chunk_ids: list[str] = Field(default_factory=list)
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    context_chunk_ids: list[str] = Field(default_factory=list)
    structured_chunk_ids: list[str] = Field(default_factory=list)
    contradicting_chunk_ids: list[str] = Field(default_factory=list)
    citation_markers: list[str] = Field(default_factory=list)
    source_count: int = 0
    supporting_source_count: int = 0
    contradicting_source_count: int = 0
    insufficient_source_count: int = 0
    red_blue_flagged: bool = False
    sources: list[EvidenceMapSourceRefView] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CitationEvidenceMapItemView(BaseModel):
    citation_key: str
    marker: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    support_set_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    context_chunk_ids: list[str] = Field(default_factory=list)
    structured_chunk_ids: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    source_count: int = 0
    sources: list[EvidenceMapSourceRefView] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceGraphEdgeView(BaseModel):
    edge_id: str
    relation: str
    from_type: str
    from_id: str
    to_type: str
    to_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceGraphView(BaseModel):
    node_count: int = 0
    edge_count: int = 0
    relation_counts: dict[str, int] = Field(default_factory=dict)
    node_type_counts: dict[str, int] = Field(default_factory=dict)
    edges: list[EvidenceGraphEdgeView] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PdfPageGeometryView(BaseModel):
    page_num: int
    page_width: float
    page_height: float
    render_scale: float = 1.5


class DiscoverySourceSummary(BaseModel):
    total: int = 0
    accepted: int = 0
    rejected: int = 0
    duplicate: int = 0
    fetch_failed: int = 0
    external: int = 0
    workspace: int = 0


class DiscoverySourceItemView(BaseModel):
    candidate_source_id: str
    discovery_stage: str = "dag_research"
    task_id: str | None = None
    coverage_ids: list[str] = Field(default_factory=list)
    claim_id: str | None = None
    query: str | None = None
    provider: str | None = None
    url: str | None = None
    title: str | None = None
    domain: str | None = None
    rank: int | None = None
    score: float | None = None
    source_family_hint: str | None = None
    source_origin: str = "unknown"
    decision: str = "accepted"
    decision_reason: str | None = None
    fetch_status: str | None = None
    run_source_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceRoutingItemView(BaseModel):
    route_id: str
    task_id: str | None = None
    coverage_ids: list[str] = Field(default_factory=list)
    query: str | None = None
    source_mode: str | None = None
    workspace_allowed: bool | None = None
    external_allowed: bool | None = None
    external_invoked: bool | None = None
    external_strategy: str | None = None
    workspace_result_count: int = 0
    final_result_count: int = 0
    preferred_source_families: list[str] = Field(default_factory=list)
    allowed_source_families: list[str] = Field(default_factory=list)
    excluded_source_families: list[str] = Field(default_factory=list)
    workspace_error: str | None = None
    latency_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceScopeEnforcementView(BaseModel):
    source_scope: str | None = None
    source_mode: str | None = None
    route_count: int = 0
    workspace_allowed_route_count: int = 0
    external_allowed_route_count: int = 0
    external_invoked_route_count: int = 0
    external_suppressed_route_count: int = 0
    workspace_result_count: int = 0
    final_result_count: int = 0
    policy_blocked_candidate_count: int = 0
    rejected_candidate_count: int = 0
    duplicate_candidate_count: int = 0
    allowed_source_families: list[str] = Field(default_factory=list)
    excluded_source_families: list[str] = Field(default_factory=list)
    frozen_document_count: int = 0
    selected_document_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class SourceLifecycleTimelineItemView(BaseModel):
    event_id: str
    event_stage: str
    event_type: str
    event_status: str
    candidate_source_id: str | None = None
    run_source_id: str | None = None
    source_origin: str | None = None
    source_family: str | None = None
    provider: str | None = None
    query: str | None = None
    url: str | None = None
    domain: str | None = None
    title: str | None = None
    document_id: str | None = None
    chunk_id: str | None = None
    claim_id: str | None = None
    citation_key: str | None = None
    task_id: str | None = None
    coverage_ids: list[str] = Field(default_factory=list)
    reason_code: str | None = None
    message: str | None = None
    sync_source: str | None = None
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchRunEventView(BaseModel):
    event_id: str
    event_type: str
    sequence: int
    payload_json: str | None = None
    created_at: str


class ArtifactSummary(BaseModel):
    artifact_id: str
    artifact_type: str
    created_at: str | None = None


class AuditArtifactView(BaseModel):
    name: str
    status: Literal["present", "not_available"]
    summary: dict[str, Any] = Field(default_factory=dict)
    raw_path: str | None = None
    raw_url: str | None = None
    message: str = "Not available"


class ArtifactContractView(BaseModel):
    artifact_contract_id: str
    status: str
    depth: str
    rag_profile: str
    red_blue_mode: str
    required_artifacts: list[dict[str, Any]] = Field(default_factory=list)
    optional_artifacts: list[dict[str, Any]] = Field(default_factory=list)
    artifact_results: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class ReportBaselineSnapshotView(BaseModel):
    baseline_snapshot_id: str
    status: str
    source_set_checksum: str
    source_summary: dict[str, Any] = Field(default_factory=dict)
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    claim_summary: dict[str, Any] = Field(default_factory=dict)
    citation_summary: dict[str, Any] = Field(default_factory=dict)
    coverage_summary: dict[str, Any] = Field(default_factory=dict)
    verifier_summary: dict[str, Any] = Field(default_factory=dict)
    artifact_contract: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class ReportClaimGraphItemView(BaseModel):
    graph_item_id: str
    claim_id: str
    claim_text: str
    support_status: str
    verifier_status: str
    resolution_status: str
    resolution_source: str
    coverage_ids: list[str] = Field(default_factory=list)
    citation_keys: list[str] = Field(default_factory=list)
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    contradicting_chunk_ids: list[str] = Field(default_factory=list)
    insufficient_chunk_ids: list[str] = Field(default_factory=list)
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    risk_level: str | None = None
    confidence: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReportCitationGraphItemView(BaseModel):
    citation_graph_item_id: str
    citation_key: str
    marker: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    run_source_ids: list[str] = Field(default_factory=list)
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    citation_safe: bool = False
    verified: bool = False
    resolution_status: str
    resolution_source: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChildRunSummary(BaseModel):
    child_run_id: str
    relation_type: str
    created_at: str | None = None


class RepairMergeSummaryView(BaseModel):
    repair_summary_id: str
    root_run_id: str
    parent_run_id: str
    child_run_id: str
    relation_type: str
    target_coverage_ids: list[str] = Field(default_factory=list)
    source_task_ids: list[str] = Field(default_factory=list)
    repair_reason: str | None = None
    child_status: str
    source_delta: dict[str, Any] = Field(default_factory=dict)
    evidence_delta: dict[str, Any] = Field(default_factory=dict)
    coverage_delta: dict[str, Any] = Field(default_factory=dict)
    claim_delta: dict[str, Any] = Field(default_factory=dict)
    citation_delta: dict[str, Any] = Field(default_factory=dict)
    report_staleness_status: str
    verifier_rerun_recommended: bool = False
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class ResearchRunListItemView(BaseModel):
    research_run_id: str
    workspace_id: str | None = None
    snapshot_id: str | None = None
    research_session_id: str | None = None
    research_session_question: str | None = None
    status: str
    title: str | None = None
    coverage_item_count: int = 0
    task_count: int = 0
    evidence_count: int = 0
    artifact_count: int = 0
    created_at: datetime
    updated_at: datetime | None = None
    completed_at: datetime | None = None


class ResearchRunTotalsView(BaseModel):
    total_runs: int
    queued_runs: int
    running_runs: int
    completed_runs: int
    failed_runs: int


class ResearchRunListView(BaseModel):
    workspace_id: str
    snapshot_summary: dict[str, Any] | None = None
    runs: list[ResearchRunListItemView]
    totals: ResearchRunTotalsView


class ResearchRunDetailView(BaseModel):
    run: ResearchRunSummary
    attempts: list[ResearchAttemptSummary]
    coverage_items: list[CoverageTraceItemView]
    task_items: list[TaskTraceItemView]
    evidence_summary: EvidenceSummary
    verification_summary: VerificationSummaryView = Field(
        default_factory=VerificationSummaryView
    )
    source_summary: RunSourceSummary = Field(default_factory=RunSourceSummary)
    source_items: list[RunSourceItemView] = Field(default_factory=list)
    discovery_summary: DiscoverySourceSummary = Field(
        default_factory=DiscoverySourceSummary
    )
    discovery_items: list[DiscoverySourceItemView] = Field(default_factory=list)
    source_scope_enforcement: SourceScopeEnforcementView | None = None
    source_route_items: list[SourceRoutingItemView] = Field(default_factory=list)
    source_lifecycle_timeline: list[SourceLifecycleTimelineItemView] = Field(
        default_factory=list
    )
    claim_evidence_items: list[ClaimEvidenceMapItemView] = Field(default_factory=list)
    citation_evidence_items: list[CitationEvidenceMapItemView] = Field(
        default_factory=list
    )
    evidence_graph: EvidenceGraphView = Field(default_factory=EvidenceGraphView)
    events: list[ResearchRunEventView]
    artifacts: list[ArtifactSummary]
    audit: dict[str, AuditArtifactView] = Field(default_factory=dict)
    artifact_contract: ArtifactContractView | None = None
    contract_warnings: list[str] = Field(default_factory=list)
    child_runs: list[ChildRunSummary]
    repair_merge_summaries: list[RepairMergeSummaryView] = Field(default_factory=list)
    report_versions: list[ReportVersionSummary]


class PaginationView(BaseModel):
    limit: int
    offset: int
    total: int
    has_more: bool = False


class ResearchRunOverviewCounts(BaseModel):
    coverage_items: int = 0
    task_items: int = 0
    documents: int = 0
    sources: int = 0
    chunks: int = 0
    claims: int = 0
    citations: int = 0
    graph_edges: int = 0
    artifacts: int = 0
    events: int = 0
    audit_panels: int = 0


class ResearchRunReportOverview(BaseModel):
    latest_report_version_id: str | None = None
    latest_report_status: str | None = None
    final_report_artifact_id: str | None = None
    report_versions: list[ReportVersionSummary] = Field(default_factory=list)


class ResearchRunOverviewView(BaseModel):
    run: ResearchRunSummary
    attempts: list[ResearchAttemptSummary] = Field(default_factory=list)
    counts: ResearchRunOverviewCounts = Field(default_factory=ResearchRunOverviewCounts)
    report: ResearchRunReportOverview = Field(default_factory=ResearchRunReportOverview)
    artifact_contract: ArtifactContractView | None = None
    verification_summary: VerificationSummaryView = Field(
        default_factory=VerificationSummaryView
    )


class ResearchRunCoverageView(BaseModel):
    coverage_items: list[CoverageTraceItemView] = Field(default_factory=list)


class ResearchRunTaskView(BaseModel):
    task_items: list[TaskTraceItemView] = Field(default_factory=list)


class ResearchRunSourcesView(BaseModel):
    source_summary: RunSourceSummary = Field(default_factory=RunSourceSummary)
    source_items: list[RunSourceItemView] = Field(default_factory=list)
    pagination: PaginationView


class ResearchRunDiscoveryView(BaseModel):
    discovery_summary: DiscoverySourceSummary = Field(
        default_factory=DiscoverySourceSummary
    )
    discovery_items: list[DiscoverySourceItemView] = Field(default_factory=list)
    source_scope_enforcement: SourceScopeEnforcementView | None = None
    source_route_items: list[SourceRoutingItemView] = Field(default_factory=list)
    pagination: PaginationView


class ResearchRunSourceLifecycleView(BaseModel):
    source_lifecycle_timeline: list[SourceLifecycleTimelineItemView] = Field(
        default_factory=list
    )
    pagination: PaginationView


class ResearchRunEvidenceMapSummaryView(BaseModel):
    source_count: int = 0
    document_count: int = 0
    chunk_count: int = 0
    claim_count: int = 0
    citation_count: int = 0
    edge_count_estimate: int = 0
    top_cited_sources: list[RunSourceItemView] = Field(default_factory=list)


class ResearchRunEvidenceMapView(BaseModel):
    evidence_graph: EvidenceGraphView = Field(default_factory=EvidenceGraphView)
    source_items: list[RunSourceItemView] = Field(default_factory=list)
    claim_evidence_items: list[ClaimEvidenceMapItemView] = Field(default_factory=list)
    citation_evidence_items: list[CitationEvidenceMapItemView] = Field(
        default_factory=list
    )


class ResearchRunClaimEvidenceView(BaseModel):
    claim_evidence_items: list[ClaimEvidenceMapItemView] = Field(default_factory=list)
    pagination: PaginationView


class ResearchRunCitationEvidenceView(BaseModel):
    citation_evidence_items: list[CitationEvidenceMapItemView] = Field(
        default_factory=list
    )
    pagination: PaginationView


class ResearchRunAuditView(BaseModel):
    audit: dict[str, AuditArtifactView] = Field(default_factory=dict)
    artifact_contract: ArtifactContractView | None = None
    contract_warnings: list[str] = Field(default_factory=list)


class ResearchRunEventsView(BaseModel):
    events: list[ResearchRunEventView] = Field(default_factory=list)
    pagination: PaginationView


class ResearchRunArtifactsView(BaseModel):
    artifacts: list[ArtifactSummary] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Report Version
# ---------------------------------------------------------------------------

class ReportVersionSummary(BaseModel):
    report_version_id: str
    version_number: int
    status: str
    source_set_checksum: str
    research_session_id: str | None = None
    research_session_question: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ReportSourceRunView(BaseModel):
    research_run_id: str
    attempt_id: str
    status: str
    evidence_count: int
    report_artifact_id: str | None = None


class CompositeCoverageSummary(BaseModel):
    total: int
    covered: int
    weak: int
    missing: int
    pending: int
    coverage_ratio: float


class ReportFollowupContextSummary(BaseModel):
    followup_context_id: str
    conversation_id: str
    scope_mode: str
    status: str
    qa_run_count: int
    created_at: datetime | None = None


class VerificationRunSummary(BaseModel):
    verification_run_id: str
    status: str
    verifier_mode: str
    finding_count: int
    created_at: datetime | None = None


class CompositeCitationMapView(BaseModel):
    citation_count: int
    parent_citation_count: int
    child_citation_count: int
    citations: list[dict[str, Any]] = Field(default_factory=list)


class ReportHeaderSummary(BaseModel):
    status: str
    depth: str | None = None
    review_mode: str | None = None
    source_scope: str | None = None
    red_blue_mode: str | None = None
    rag_profile: str | None = None
    max_dag_tasks: int | None = None
    citation_count: int = 0
    warning_count: int = 0
    warning_labels: list[str] = Field(default_factory=list)
    baseline_status: str | None = None
    artifact_contract_status: str | None = None
    claim_graph_status: str | None = None
    citation_graph_status: str | None = None
    label: str


class ReportVersionListView(BaseModel):
    items: list[ReportVersionSummary]


class ReportVersionFullView(BaseModel):
    report_version: ReportVersionSummary
    header_summary: ReportHeaderSummary
    final_report: str | None = None
    citation_map: CompositeCitationMapView | None = None
    source_runs: list[ReportSourceRunView]
    coverage_summary: CompositeCoverageSummary
    coverage_items: list[CoverageTraceItemView] = Field(default_factory=list)
    evidence_summary: EvidenceSummary
    followup_contexts: list[ReportFollowupContextSummary]
    verification_runs: list[VerificationRunSummary]
    audit: dict[str, AuditArtifactView] = Field(default_factory=dict)
    baseline_snapshot: ReportBaselineSnapshotView | None = None
    artifact_contract: ArtifactContractView | None = None
    claim_graph_items: list[ReportClaimGraphItemView] = Field(default_factory=list)
    citation_graph_items: list[ReportCitationGraphItemView] = Field(
        default_factory=list
    )


# ---------------------------------------------------------------------------
# Evidence Resolver
# ---------------------------------------------------------------------------

class EvidenceResolveTarget(BaseModel):
    kind: Literal[
        "message_citation",
        "report_citation",
        "global_evidence_ref",
        "chunk",
        "verification_finding",
    ]
    id: str | None = None
    ref: str | None = None
    report_version_id: str | None = None
    citation_key: str | None = None


class EvidenceResolveView(BaseModel):
    target: EvidenceResolveTarget
    resolved: bool
    source_title: str | None = None
    source_type: str | None = None
    workspace_source_id: str | None = None
    source_asset_id: str | None = None
    chunk_id: str | None = None
    chunk_ids: list[str] = Field(default_factory=list)
    document_id: str | None = None
    document_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    citation_key: str | None = None
    citation_marker: str | None = None
    report_anchor: str | None = None
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    trace_status: str | None = None
    resolution_status: str | None = None
    resolution_source: str | None = None
    citation_safe: bool | None = None
    verified: bool | None = None
    evidence_id: str | None = None
    global_evidence_ref: str | None = None
    text: str | None = None
    score: float | None = None
    provider: str | None = None
    is_external_source: bool | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None


class EvidenceResolveBatchView(BaseModel):
    results: list[EvidenceResolveView]


# ---------------------------------------------------------------------------
# Source Library
# ---------------------------------------------------------------------------

class SourceListItemView(BaseModel):
    workspace_source_id: str
    source_asset_id: str | None = None
    display_name: str
    source_type: str
    status: str
    ingestion_status: str | None = None
    chunk_count: int | None = None
    last_ingestion_job_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    is_deleted: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class IngestionEventSummaryView(BaseModel):
    event_id: str
    job_id: str
    event_type: str
    created_at: datetime | None = None
    status: str = "running"
    severity: Literal["info", "warning", "error"] = "info"
    message: str | None = None
    stage: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class IngestionJobSummaryView(BaseModel):
    job_id: str
    workspace_source_id: str | None = None
    status: str
    current_stage: str | None = None
    progress_current: int = 0
    progress_total: int = 0
    created_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    latest_event: IngestionEventSummaryView | None = None


class SourceLibraryTotals(BaseModel):
    total_sources: int
    ready_sources: int
    failed_sources: int
    ingesting_sources: int = 0
    pending_sources: int = 0
    running_jobs: int
    total_chunks: int | None = None
    health_status: Literal["empty", "healthy", "ingesting", "attention_needed"]


class SourceLibraryView(BaseModel):
    workspace_id: str
    sources: list[SourceListItemView]
    active_jobs: list[IngestionJobSummaryView]
    recent_events: list[IngestionEventSummaryView] = Field(default_factory=list)
    totals: SourceLibraryTotals


class ChunkPreviewItem(BaseModel):
    chunk_id: str
    text_preview: str
    token_count: int | None = None
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidencePreviewItem(BaseModel):
    chunk_id: str
    document_id: str
    source_title: str | None = None
    source_family: str | None = None
    citation_safe: bool = False
    text_preview: str
    token_count: int | None = None
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChunkDocumentView(BaseModel):
    document_id: str
    title: str | None = None
    source_type: str | None = None
    file_kind: str | None = None
    content_type: str | None = None
    source_family: str | None = None
    source_url: str | None = None
    chunk_count: int = 0
    citation_safe: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChunkQualitySummaryView(BaseModel):
    total_chunks: int = 0
    total_tokens: int = 0
    avg_tokens: float = 0.0
    max_tokens: int = 0
    empty_or_near_empty_chunks: int = 0
    oversized_chunks: int = 0
    chunks_without_section: int = 0
    chunks_without_position: int = 0
    table_chunks: int = 0
    visual_chunks: int = 0
    equation_chunks: int = 0
    duplicate_chunk_hashes: int = 0
    quality_flag_counts: dict[str, int] = Field(default_factory=dict)


class ChunkListItemView(BaseModel):
    chunk_id: str
    document_id: str
    chunk_index: int
    text_preview: str
    token_count: int
    char_start: int | None = None
    char_end: int | None = None
    page_num: int | None = None
    page_range: list[int] = Field(default_factory=list)
    section_title: str | None = None
    section_path: list[str] = Field(default_factory=list)
    block_types: list[str] = Field(default_factory=list)
    layout_types: list[str] = Field(default_factory=list)
    has_table: bool = False
    has_visual: bool = False
    has_equation: bool = False
    has_code: bool = False
    quality_flags: list[str] = Field(default_factory=list)
    positions: list[list[float | int]] = Field(default_factory=list)
    retrieval_routes: list[str] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    citation_keys: list[str] = Field(default_factory=list)
    support_labels: list[str] = Field(default_factory=list)
    final_score: float | None = None
    selected_for_writer: bool = False
    verified: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChunkNeighborsView(BaseModel):
    previous_chunk_id: str | None = None
    next_chunk_id: str | None = None
    parent_chunk_id: str | None = None
    child_chunk_ids: list[str] = Field(default_factory=list)


class ChunkDetailView(BaseModel):
    workspace_id: str
    workspace_source_id: str | None = None
    chunk: ChunkListItemView
    document: ChunkDocumentView
    text: str
    markdown: str | None = None
    structured_payload: dict[str, Any] = Field(default_factory=dict)
    neighbors: ChunkNeighborsView = Field(default_factory=ChunkNeighborsView)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceChunkListView(BaseModel):
    workspace_id: str
    workspace_source_id: str
    document: ChunkDocumentView
    chunks: list[ChunkListItemView]
    summary: ChunkQualitySummaryView


class RunChunkListView(BaseModel):
    workspace_id: str
    run_id: str
    attempt_id: str | None = None
    evidence_store_path: str | None = None
    chunks: list[ChunkListItemView]
    summary: ChunkQualitySummaryView
    document_count: int = 0
    pagination: PaginationView | None = None


class SourceHistoricalRunView(BaseModel):
    research_run_id: str
    run_source_id: str | None = None
    relationship: Literal["promoted", "reused", "promoted_and_reused"] = "reused"
    promotion_status: str | None = None
    promotion_mode: str | None = None
    source_origin: str | None = None
    source_family: str | None = None
    citation_count: int = 0
    evidence_count: int = 0
    verified: bool = False
    trust_score: float | None = None
    task_ids: list[str] = Field(default_factory=list)
    coverage_ids: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceLifecycleSummaryView(BaseModel):
    canonical_url: str | None = None
    promotion_count: int = 0
    historical_run_count: int = 0
    reused_run_count: int = 0
    verified_promotion_count: int = 0
    total_citation_count: int = 0
    total_evidence_count: int = 0
    trust_score: float | None = None
    first_promoted_at: datetime | None = None
    last_promoted_at: datetime | None = None
    last_used_at: datetime | None = None
    promotion_modes: list[str] = Field(default_factory=list)
    source_families: list[str] = Field(default_factory=list)
    url_dedupe_keys: list[str] = Field(default_factory=list)


class SourceDetailView(BaseModel):
    source: SourceListItemView
    ingestion_jobs: list[IngestionJobSummaryView]
    ingestion_events: list[IngestionEventSummaryView] = Field(default_factory=list)
    chunk_preview: list[ChunkPreviewItem]
    evidence_preview: list[EvidencePreviewItem] = Field(default_factory=list)
    lifecycle_summary: SourceLifecycleSummaryView = Field(
        default_factory=SourceLifecycleSummaryView
    )
    historical_runs: list[SourceHistoricalRunView] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# QA Conversation View
# ---------------------------------------------------------------------------

class ConversationSummaryView(BaseModel):
    conversation_id: str
    workspace_id: str
    title: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime | None = None


class MessageCitationView(BaseModel):
    citation_id: str
    message_id: str | None = None
    chunk_id: str | None = None
    evidence_id: str | None = None
    global_evidence_ref: str | None = None
    source_title: str | None = None
    quote_preview: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageView(BaseModel):
    message_id: str
    conversation_id: str | None = None
    role: str
    content: str
    created_at: datetime
    citations: list[MessageCitationView] = Field(default_factory=list)
    qa_run_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class QARunSummaryView(BaseModel):
    qa_run_id: str
    conversation_id: str | None = None
    status: str
    user_message_id: str | None = None
    assistant_message_id: str | None = None
    citation_count: int = 0
    insufficient_evidence: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime | None = None


class ConversationDetailView(BaseModel):
    conversation: ConversationSummaryView
    messages: list[MessageView]
    qa_runs: list[QARunSummaryView] = Field(default_factory=list)
    latest_qa_run: QARunSummaryView | None = None


# ---------------------------------------------------------------------------
# Research Control View
# ---------------------------------------------------------------------------

class ResearchPlanSummaryView(BaseModel):
    plan_id: str
    title: str | None = None
    research_session_id: str | None = None
    research_session_question: str | None = None
    status: str
    version: int | None = None
    version_id: str | None = None
    content_hash: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    confirmed_at: datetime | None = None
    is_active: bool = False


class CoverageSummaryView(BaseModel):
    coverage_id: str
    plan_id: str | None = None
    research_session_id: str | None = None
    research_session_question: str | None = None
    status: str
    version: int | None = None
    version_id: str | None = None
    content_hash: str | None = None
    item_count: int = 0
    confirmed_item_count: int | None = None
    created_at: datetime
    updated_at: datetime | None = None
    confirmed_at: datetime | None = None
    is_active: bool = False


class DAGPlanSummaryView(BaseModel):
    dag_plan_id: str
    title: str | None = None
    research_session_id: str
    research_session_question: str | None = None
    status: str
    task_count: int = 0
    auto_confirm: bool = False
    review_deadline_at: datetime | None = None
    research_run_id: str | None = None
    report_version_id: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    confirmed_at: datetime | None = None
    is_active: bool = False


class ResearchControlSourceSummary(BaseModel):
    total_sources: int
    ready_sources: int
    selected_sources: int | None = None
    has_ready_sources: bool


class SnapshotSummaryView(BaseModel):
    snapshot_id: str | None = None
    plan_id: str | None = None
    coverage_id: str | None = None
    status: str | None = None
    compiled_at: datetime | None = None
    can_start_research_run: bool = False


class ResearchControlWarningView(BaseModel):
    code: str
    message: str
    severity: Literal["info", "warning", "error"]


class ResearchControlView(BaseModel):
    workspace_id: str
    active_plan: ResearchPlanSummaryView | None = None
    plan_versions: list[ResearchPlanSummaryView] = Field(default_factory=list)
    active_coverage: CoverageSummaryView | None = None
    coverage_versions: list[CoverageSummaryView] = Field(default_factory=list)
    active_dag_plan: DAGPlanSummaryView | None = None
    dag_plan_versions: list[DAGPlanSummaryView] = Field(default_factory=list)
    source_summary: ResearchControlSourceSummary
    snapshot_summary: SnapshotSummaryView | None = None
    warnings: list[ResearchControlWarningView] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Verification List View
# ---------------------------------------------------------------------------

class VerificationRunSummaryView(BaseModel):
    verification_run_id: str
    workspace_id: str | None = None
    report_version_id: str | None = None
    report_status: str | None = None
    root_run_id: str | None = None
    research_session_id: str | None = None
    research_session_question: str | None = None
    status: str
    verifier_mode: str | None = None
    finding_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    created_at: datetime
    completed_at: datetime | None = None


class VerificationListView(BaseModel):
    workspace_id: str
    verification_runs: list[VerificationRunSummaryView]


class VerificationDetailView(BaseModel):
    verification_run: VerificationRunSummaryView
    findings: list[dict[str, Any]] = Field(default_factory=list)
    audit: dict[str, AuditArtifactView] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Report History List View
# ---------------------------------------------------------------------------

class ReportVersionListItemView(BaseModel):
    report_version_id: str
    workspace_id: str | None = None
    status: str
    citation_count: int = 0
    source_run_count: int = 0
    created_at: datetime
    completed_at: datetime | None = None
