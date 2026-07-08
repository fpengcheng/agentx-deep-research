"""Guided Research enums."""

from enum import StrEnum


class GuidedResearchStatus(StrEnum):
    CREATED = "created"
    GENERATING_COVERAGE = "generating_coverage"
    COVERAGE_REVIEW = "coverage_review"
    CONFIRMING = "confirming"
    COMPILING_SNAPSHOT = "compiling_snapshot"
    STARTING_RUN = "starting_run"
    RUN_STARTED = "run_started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
