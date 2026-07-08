"""Repair policy for bounded dynamic DAG revisions."""

from __future__ import annotations

from open_deep_research.configuration import Configuration
from open_deep_research.dynamic_dag.budget_policy import budget_allows_coverage_repair
from open_deep_research.dynamic_dag.schemas import (
    DynamicEvent,
    DynamicEventType,
    RepairDecision,
    RepairPolicyInput,
    RepairPolicyOutput,
)

REPAIRABLE_EVENTS = {
    DynamicEventType.COVERAGE_MISSING,
    DynamicEventType.COVERAGE_WEAK,
    DynamicEventType.COVERAGE_SHALLOW,
    DynamicEventType.COVERAGE_CONTRADICTED,
    DynamicEventType.RETRIEVAL_EMPTY,
    DynamicEventType.TASK_DEGRADED,
    DynamicEventType.PROVIDER_UNAVAILABLE,
}


def decide_repair(
    *,
    policy_input: RepairPolicyInput,
    configurable: Configuration,
) -> RepairPolicyOutput:
    if not policy_input.events:
        return RepairPolicyOutput(
            decision=RepairDecision.NO_REPAIR,
            reason="No dynamic events detected.",
            selected_events=[],
            recommended_actions=[],
            budget_allowed=True,
        )

    if policy_input.revision_count >= configurable.max_dynamic_revisions:
        return _gap_note_output(policy_input.events, "max_dynamic_revisions reached")

    selected_events: list[DynamicEvent] = []
    skipped_for_budget: list[str] = []
    skipped_for_failures: list[str] = []
    for event in policy_input.events:
        if event.event_type not in REPAIRABLE_EVENTS:
            continue
        if (
            configurable.dynamic_repair_high_priority_only
            and event.severity != "high"
            and event.event_type != DynamicEventType.PROVIDER_UNAVAILABLE
        ):
            continue
        repairable_coverage_ids = []
        for coverage_id in event.affected_coverage_ids:
            if (
                policy_input.previous_failed_repairs.get(coverage_id, 0)
                >= configurable.dynamic_repair_stop_after_failed_attempts
            ):
                skipped_for_failures.append(coverage_id)
                continue
            if not budget_allows_coverage_repair(
                coverage_id=coverage_id,
                budget_state=policy_input.budget_state,
                configurable=configurable,
            ):
                skipped_for_budget.append(coverage_id)
                continue
            repairable_coverage_ids.append(coverage_id)
        if repairable_coverage_ids:
            selected_events.append(event)

    if selected_events and configurable.enable_targeted_repair:
        recommended_actions = ["ADD_TASK"]
        if any(event.event_type == DynamicEventType.PROVIDER_UNAVAILABLE for event in selected_events):
            recommended_actions.append("SOURCE_SWITCH")
        return RepairPolicyOutput(
            decision=RepairDecision.TARGETED_REPAIR,
            reason="High-priority dynamic events can be repaired within budget.",
            selected_events=selected_events,
            recommended_actions=recommended_actions,
            budget_allowed=True,
            metadata={
                "skipped_for_budget": sorted(set(skipped_for_budget)),
                "skipped_for_failures": sorted(set(skipped_for_failures)),
            },
        )

    if skipped_for_budget:
        return _gap_note_output(policy_input.events, "dynamic repair budget exhausted")
    if skipped_for_failures:
        return _gap_note_output(policy_input.events, "coverage repair failed too many times")

    low_priority_events = [
        event
        for event in policy_input.events
        if event.event_type in REPAIRABLE_EVENTS and event.severity != "high"
    ]
    if low_priority_events:
        return _gap_note_output(low_priority_events, "low-priority dynamic events use gap notes")

    return RepairPolicyOutput(
        decision=RepairDecision.NO_REPAIR,
        reason="No repairable dynamic events selected.",
        selected_events=[],
        recommended_actions=[],
        budget_allowed=not policy_input.budget_state.budget_exhausted,
    )


def _gap_note_output(events: list[DynamicEvent], reason: str) -> RepairPolicyOutput:
    return RepairPolicyOutput(
        decision=RepairDecision.WRITE_GAP_NOTE,
        reason=reason,
        selected_events=events,
        recommended_actions=["WRITE_GAP_NOTE"],
        budget_allowed=False,
    )

