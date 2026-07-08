from enum import StrEnum


class ResearchSessionStatus(StrEnum):
    CREATED = "created"
    COVERAGE_PLAN_GENERATING = "coverage_plan_generating"
    COVERAGE_PLAN_REVIEW = "coverage_plan_review"
    COVERAGE_PLAN_CONFIRMING = "coverage_plan_confirming"
    DAG_PLAN_GENERATING = "dag_plan_generating"
    DAG_PLAN_REVIEW = "dag_plan_review"
    DAG_PLAN_CONFIRMING = "dag_plan_confirming"
    RESEARCH_RUN_STARTING = "research_run_starting"
    RESEARCH_RUNNING = "research_running"
    RESEARCH_COMPLETED = "research_completed"
    REPORT_GENERATING = "report_generating"
    REPORT_PROCESSING = "report_processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = frozenset({
    ResearchSessionStatus.CREATED,
    ResearchSessionStatus.COVERAGE_PLAN_GENERATING,
    ResearchSessionStatus.COVERAGE_PLAN_REVIEW,
    ResearchSessionStatus.COVERAGE_PLAN_CONFIRMING,
    ResearchSessionStatus.DAG_PLAN_GENERATING,
    ResearchSessionStatus.DAG_PLAN_REVIEW,
    ResearchSessionStatus.DAG_PLAN_CONFIRMING,
    ResearchSessionStatus.RESEARCH_RUN_STARTING,
    ResearchSessionStatus.RESEARCH_RUNNING,
    ResearchSessionStatus.REPORT_GENERATING,
})

CANCELLABLE_STATUSES = frozenset({
    ResearchSessionStatus.COVERAGE_PLAN_GENERATING,
    ResearchSessionStatus.COVERAGE_PLAN_REVIEW,
    ResearchSessionStatus.DAG_PLAN_GENERATING,
    ResearchSessionStatus.DAG_PLAN_REVIEW,
})

TERMINAL_STATUSES = frozenset({
    ResearchSessionStatus.COMPLETED,
    ResearchSessionStatus.FAILED,
    ResearchSessionStatus.CANCELLED,
})
