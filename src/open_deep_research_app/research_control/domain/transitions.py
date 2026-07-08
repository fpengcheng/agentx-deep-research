"""State transition guards for research control entities."""

from __future__ import annotations

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_control.domain.enums import (
    CoverageVersionStatus,
    PlanVersionStatus,
)
from open_deep_research_app.research_control.domain.errors import INVALID_STATE_TRANSITION


def ensure_plan_version_transition(current: str, target: str) -> None:
    allowed = {
        PlanVersionStatus.draft.value: {PlanVersionStatus.confirmed.value},
        PlanVersionStatus.confirmed.value: {PlanVersionStatus.superseded.value},
        PlanVersionStatus.superseded.value: set(),
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=f"Plan version transition {current} -> {target} is not allowed.",
            status_code=409,
        )


def ensure_coverage_version_transition(current: str, target: str) -> None:
    if current in (PlanVersionStatus.draft.value, PlanVersionStatus.confirmed.value):
        if target == CoverageVersionStatus.stale.value:
            return
    allowed = {
        CoverageVersionStatus.draft.value: {CoverageVersionStatus.confirmed.value},
        CoverageVersionStatus.confirmed.value: {CoverageVersionStatus.superseded.value},
        CoverageVersionStatus.superseded.value: set(),
        CoverageVersionStatus.stale.value: set(),
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=f"Coverage version transition {current} -> {target} is not allowed.",
            status_code=409,
        )
