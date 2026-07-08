"""State transition guards for research progression entities."""

from __future__ import annotations

from open_deep_research_app.research_progression.domain.enums import (
    FollowupContextStatus,
    ReportVersionStatus,
    VerificationRunStatus,
)

RV_TRANSITIONS: dict[ReportVersionStatus, set[ReportVersionStatus]] = {
    ReportVersionStatus.queued: {
        ReportVersionStatus.running,
        ReportVersionStatus.canceled,
        ReportVersionStatus.failed,
    },
    ReportVersionStatus.running: {
        ReportVersionStatus.completed,
        ReportVersionStatus.failed,
        ReportVersionStatus.canceled,
    },
    ReportVersionStatus.completed: set(),
    ReportVersionStatus.failed: set(),
    ReportVersionStatus.canceled: set(),
}

RV_TERMINAL: set[ReportVersionStatus] = {
    ReportVersionStatus.completed,
    ReportVersionStatus.failed,
    ReportVersionStatus.canceled,
}

RV_CANCELABLE: set[ReportVersionStatus] = {
    ReportVersionStatus.queued,
    ReportVersionStatus.running,
}

VR_TRANSITIONS: dict[VerificationRunStatus, set[VerificationRunStatus]] = {
    VerificationRunStatus.queued: {
        VerificationRunStatus.running,
        VerificationRunStatus.canceled,
        VerificationRunStatus.failed,
    },
    VerificationRunStatus.running: {
        VerificationRunStatus.completed,
        VerificationRunStatus.failed,
        VerificationRunStatus.canceled,
    },
    VerificationRunStatus.completed: set(),
    VerificationRunStatus.failed: set(),
    VerificationRunStatus.canceled: set(),
}

VR_TERMINAL: set[VerificationRunStatus] = {
    VerificationRunStatus.completed,
    VerificationRunStatus.failed,
    VerificationRunStatus.canceled,
}

FU_TRANSITIONS: dict[FollowupContextStatus, set[FollowupContextStatus]] = {
    FollowupContextStatus.active: {FollowupContextStatus.archived},
    FollowupContextStatus.archived: {FollowupContextStatus.active},
}

FU_TERMINAL: set[FollowupContextStatus] = {
    FollowupContextStatus.archived,
}


def can_transition_rv(
    current: ReportVersionStatus,
    target: ReportVersionStatus,
) -> bool:
    return target in RV_TRANSITIONS.get(current, set())


def is_terminal_rv(status: ReportVersionStatus) -> bool:
    return status in RV_TERMINAL


def is_cancelable_rv(status: ReportVersionStatus) -> bool:
    return status in RV_CANCELABLE


def can_transition_vr(
    current: VerificationRunStatus,
    target: VerificationRunStatus,
) -> bool:
    return target in VR_TRANSITIONS.get(current, set())


def is_terminal_vr(status: VerificationRunStatus) -> bool:
    return status in VR_TERMINAL


def can_transition_fu(
    current: FollowupContextStatus,
    target: FollowupContextStatus,
) -> bool:
    return target in FU_TRANSITIONS.get(current, set())


def is_terminal_fu(status: FollowupContextStatus) -> bool:
    return status in FU_TERMINAL
