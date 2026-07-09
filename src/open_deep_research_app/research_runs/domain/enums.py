"""Phase 5 domain enums."""

from __future__ import annotations

from enum import Enum


class ResearchRunStatus(str, Enum):
    queued = "queued"
    running = "running"
    cancel_requested = "cancel_requested"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"


class ResearchRunOutcome(str, Enum):
    complete = "complete"
    partial = "partial"
    insufficient = "insufficient"


class ResearchAttemptStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"
    interrupted = "interrupted"


class ResearchArtifactType(str, Enum):
    compiled_input = "compiled_input"
    dag_plan = "dag_plan"
    dag_execution_trace = "dag_execution_trace"
    evidence_summary = "evidence_summary"
    coverage_evidence_pack = "coverage_evidence_pack"
    coverage_trace = "coverage_trace"
    synthesis_findings = "synthesis_findings"
    writer_trace = "writer_trace"
    run_manifest = "run_manifest"
    canonical_effective_config = "canonical_effective_config"
    resolved_model_matrix = "resolved_model_matrix"
    evidence_acceptance_summary = "evidence_acceptance_summary"
    claim_support_sets = "claim_support_sets"
    citation_render_trace = "citation_render_trace"
    red_blue_audit = "red_blue_audit"
    final_report = "final_report"
    engine_result = "engine_result"
    failure_diagnostic = "failure_diagnostic"


class ResearchRunEventType(str, Enum):
    run_queued = "run_queued"
    attempt_started = "attempt_started"
    snapshot_validation_started = "snapshot_validation_started"
    snapshot_validated = "snapshot_validated"
    source_scope_validation_started = "source_scope_validation_started"
    source_scope_validated = "source_scope_validated"
    settings_loaded = "settings_loaded"
    coverage_validated = "coverage_validated"
    dag_planning_started = "dag_planning_started"
    dag_planned = "dag_planned"
    task_started = "task_started"
    task_completed = "task_completed"
    task_failed = "task_failed"
    coverage_trace_built = "coverage_trace_built"
    report_generation_started = "report_generation_started"
    report_generated = "report_generated"
    cancel_requested = "cancel_requested"
    run_completed = "run_completed"
    run_failed = "run_failed"
    run_canceled = "run_canceled"
    worker_interrupted = "worker_interrupted"
