"""State transition guards for report review entities (re-exported from research_progression)."""

from __future__ import annotations

from open_deep_research_app.research_progression.domain.transitions import (
    FU_TERMINAL,
    FU_TRANSITIONS,
    RV_CANCELABLE,
    RV_TERMINAL,
    RV_TRANSITIONS,
    VR_TERMINAL,
    VR_TRANSITIONS,
    can_transition_fu,
    can_transition_rv,
    can_transition_vr,
    is_cancelable_rv,
    is_terminal_fu,
    is_terminal_rv,
    is_terminal_vr,
)

__all__ = [
    "FU_TERMINAL",
    "FU_TRANSITIONS",
    "RV_CANCELABLE",
    "RV_TERMINAL",
    "RV_TRANSITIONS",
    "VR_TERMINAL",
    "VR_TRANSITIONS",
    "can_transition_fu",
    "can_transition_rv",
    "can_transition_vr",
    "is_cancelable_rv",
    "is_terminal_fu",
    "is_terminal_rv",
    "is_terminal_vr",
]
