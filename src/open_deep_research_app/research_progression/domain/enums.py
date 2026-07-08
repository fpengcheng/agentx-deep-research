"""Phase 6 domain enums for research progression."""

from __future__ import annotations

from enum import Enum


class ResearchRunRelationType(str, Enum):
    coverage_rerun = "coverage_rerun"
    task_rerun = "task_rerun"


class SnapshotDerivationType(str, Enum):
    targeted_coverage = "targeted_coverage"
    targeted_task = "targeted_task"


class ReportVersionStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"


class FollowupContextStatus(str, Enum):
    active = "active"
    archived = "archived"


class VerificationRunStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"


class VerifierMode(str, Enum):
    standard = "standard"
    existing_audit = "existing_audit"  # backward-compat alias for standard
    deterministic_lite = "deterministic_lite"
    semantic_lite = "semantic_lite"


class VerificationFindingType(str, Enum):
    unsupported_claim = "unsupported_claim"
    weak_claim_support = "weak_claim_support"
    citation_missing = "citation_missing"
    citation_unresolved = "citation_unresolved"
    contradiction = "contradiction"
    source_constraint_violation = "source_constraint_violation"
    weak_source = "weak_source"
    weak_coverage = "weak_coverage"
    missing_coverage = "missing_coverage"
    risky_prediction = "risky_prediction"
    report_generation_warning = "report_generation_warning"


class FindingSeverity(str, Enum):
    info = "info"
    warning = "warning"
    error = "error"
    critical = "critical"


class SourceRole(str, Enum):
    root = "root"
    coverage_rerun = "coverage_rerun"
    task_rerun = "task_rerun"


class ResearchSourceMode(str, Enum):
    workspace_only = "workspace_only"
    workspace_preferred = "workspace_preferred"
    hybrid = "hybrid"
