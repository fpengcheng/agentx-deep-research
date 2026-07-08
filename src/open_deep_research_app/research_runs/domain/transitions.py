"""State transition guards for ResearchRun and Attempt statuses."""

from __future__ import annotations

from open_deep_research_app.research_runs.domain.enums import (
    ResearchAttemptStatus,
    ResearchRunStatus,
)

# Allowed transitions for ResearchRun status
RUN_TRANSITIONS: dict[ResearchRunStatus, set[ResearchRunStatus]] = {
    ResearchRunStatus.queued: {
        ResearchRunStatus.running,
        ResearchRunStatus.canceled,
        ResearchRunStatus.failed,
    },
    ResearchRunStatus.running: {
        ResearchRunStatus.completed,
        ResearchRunStatus.failed,
        ResearchRunStatus.cancel_requested,
    },
    ResearchRunStatus.cancel_requested: {
        ResearchRunStatus.canceled,
        ResearchRunStatus.failed,
    },
    ResearchRunStatus.completed: set(),
    ResearchRunStatus.failed: set(),
    ResearchRunStatus.canceled: set(),
}

# Terminal run statuses
TERMINAL_RUN_STATUSES: set[ResearchRunStatus] = {
    ResearchRunStatus.completed,
    ResearchRunStatus.failed,
    ResearchRunStatus.canceled,
}

# Retryable run statuses
RETRYABLE_RUN_STATUSES: set[ResearchRunStatus] = {
    ResearchRunStatus.failed,
    ResearchRunStatus.canceled,
}

# Cancelable run statuses
CANCELABLE_RUN_STATUSES: set[ResearchRunStatus] = {
    ResearchRunStatus.queued,
    ResearchRunStatus.running,
}

# Allowed transitions for Attempt status
ATTEMPT_TRANSITIONS: dict[ResearchAttemptStatus, set[ResearchAttemptStatus]] = {
    ResearchAttemptStatus.queued: {
        ResearchAttemptStatus.running,
        ResearchAttemptStatus.canceled,
    },
    ResearchAttemptStatus.running: {
        ResearchAttemptStatus.completed,
        ResearchAttemptStatus.failed,
        ResearchAttemptStatus.interrupted,
    },
    ResearchAttemptStatus.completed: set(),
    ResearchAttemptStatus.failed: set(),
    ResearchAttemptStatus.canceled: set(),
    ResearchAttemptStatus.interrupted: set(),
}

# Terminal attempt statuses
TERMINAL_ATTEMPT_STATUSES: set[ResearchAttemptStatus] = {
    ResearchAttemptStatus.completed,
    ResearchAttemptStatus.failed,
    ResearchAttemptStatus.canceled,
    ResearchAttemptStatus.interrupted,
}


def can_transition_run(
    current: ResearchRunStatus,
    target: ResearchRunStatus,
) -> bool:
    return target in RUN_TRANSITIONS.get(current, set())


def can_transition_attempt(
    current: ResearchAttemptStatus,
    target: ResearchAttemptStatus,
) -> bool:
    return target in ATTEMPT_TRANSITIONS.get(current, set())


def is_terminal_run(status: ResearchRunStatus) -> bool:
    return status in TERMINAL_RUN_STATUSES


def is_terminal_attempt(status: ResearchAttemptStatus) -> bool:
    return status in TERMINAL_ATTEMPT_STATUSES


def is_retryable(status: ResearchRunStatus) -> bool:
    return status in RETRYABLE_RUN_STATUSES


def is_cancelable(status: ResearchRunStatus) -> bool:
    return status in CANCELABLE_RUN_STATUSES
