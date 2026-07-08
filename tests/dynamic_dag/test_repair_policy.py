from open_deep_research.configuration import Configuration
from open_deep_research.dynamic_dag import DynamicEvent, DynamicEventType
from open_deep_research.dynamic_dag.budget_policy import build_budget_state
from open_deep_research.dynamic_dag.repair_policy import decide_repair
from open_deep_research.dynamic_dag.schemas import RepairDecision, RepairPolicyInput


def _event(priority="high"):
    return DynamicEvent(
        event_id="DYN_EVT_001",
        event_type=DynamicEventType.COVERAGE_MISSING,
        triggered_by="coverage_checker",
        affected_task_ids=["T1"],
        affected_coverage_ids=["COV_001"],
        severity=priority,
        reason="No evidence.",
    )


def test_high_priority_missing_triggers_targeted_repair():
    config = Configuration()
    budget_state = build_budget_state(
        run_id="run",
        configurable=config,
        existing_tasks=[],
        revision_count=0,
        dynamic_tasks_created=0,
        queries_by_coverage={},
        new_evidence_by_coverage={},
    )

    output = decide_repair(
        policy_input=RepairPolicyInput(
            events=[_event()],
            budget_state=budget_state,
            provider_state=None,
            coverage_state=None,
            revision_count=0,
            previous_failed_repairs={},
        ),
        configurable=config,
    )

    assert output.decision == RepairDecision.TARGETED_REPAIR
    assert output.recommended_actions == ["ADD_TASK"]


def test_budget_exhausted_writes_gap_note():
    config = Configuration(max_dynamic_revisions=1)
    budget_state = build_budget_state(
        run_id="run",
        configurable=config,
        existing_tasks=[],
        revision_count=1,
        dynamic_tasks_created=0,
        queries_by_coverage={},
        new_evidence_by_coverage={},
    )

    output = decide_repair(
        policy_input=RepairPolicyInput(
            events=[_event()],
            budget_state=budget_state,
            provider_state=None,
            coverage_state=None,
            revision_count=1,
            previous_failed_repairs={},
        ),
        configurable=config,
    )

    assert output.decision == RepairDecision.WRITE_GAP_NOTE


def test_same_coverage_failed_twice_writes_gap_note():
    config = Configuration(dynamic_repair_stop_after_failed_attempts=2)
    budget_state = build_budget_state(
        run_id="run",
        configurable=config,
        existing_tasks=[],
        revision_count=0,
        dynamic_tasks_created=0,
        queries_by_coverage={},
        new_evidence_by_coverage={},
    )

    output = decide_repair(
        policy_input=RepairPolicyInput(
            events=[_event()],
            budget_state=budget_state,
            provider_state=None,
            coverage_state=None,
            revision_count=0,
            previous_failed_repairs={"COV_001": 2},
        ),
        configurable=config,
    )

    assert output.decision == RepairDecision.WRITE_GAP_NOTE

