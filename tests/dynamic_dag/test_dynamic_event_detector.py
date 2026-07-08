from open_deep_research.dag.task_schema import ResearchTask, TaskState
from open_deep_research.dynamic_dag import (
    DynamicEventType,
    build_coverage_depth_trace,
    detect_dynamic_events,
)


def test_detects_coverage_missing_retrieval_empty_and_task_degraded():
    coverage_trace = {
        "items": [
            {
                "coverage_id": "COV_001",
                "priority": "high",
                "status": "missing",
                "assigned_task_ids": ["T1"],
                "evidence_ids": [],
                "gap_reason": "No linked evidence.",
            }
        ],
        "high_priority_gaps": ["COV_001"],
    }
    task = ResearchTask(
        task_id="T1",
        title="Research",
        task_type="research",
        objective="Find evidence",
        query="evidence",
        coverage_ids=["COV_001"],
    )
    task.state = TaskState.DEGRADED
    task.error = "mock failure"

    depth_trace = build_coverage_depth_trace(
        coverage_trace=coverage_trace,
        evidence_rows=[],
    )
    events = detect_dynamic_events(
        coverage_trace=coverage_trace,
        coverage_depth_trace=depth_trace,
        retrieval_trace=[
            {
                "task_id": "T1",
                "retrieval_status": "failed",
                "coverage_ids": ["COV_001"],
            }
        ],
        retrieval_broker_trace=[],
        tasks=[task],
    )

    event_types = {event.event_type for event in events}
    assert DynamicEventType.COVERAGE_MISSING in event_types
    assert DynamicEventType.RETRIEVAL_EMPTY in event_types
    assert DynamicEventType.TASK_DEGRADED in event_types
    assert all(event.reason for event in events)
    assert all(event.affected_coverage_ids for event in events)


def test_covered_but_shallow_item_generates_depth_signal():
    coverage_trace = {
        "items": [
            {
                "coverage_id": "COV_001",
                "priority": "high",
                "status": "covered",
                "assigned_task_ids": ["T1"],
                "evidence_ids": ["E1"],
            }
        ],
        "high_priority_gaps": [],
    }

    depth_trace = build_coverage_depth_trace(
        coverage_trace=coverage_trace,
        evidence_rows=[
            {
                "id": 1,
                "task_id": "T1",
                "evidence_quality": "low",
                "search_provider_chain": ["web"],
                "metadata": {"coverage_ids": ["COV_001"], "source_family": "web"},
            }
        ],
    )
    events = detect_dynamic_events(
        coverage_trace=coverage_trace,
        coverage_depth_trace=depth_trace,
        retrieval_trace=[],
        retrieval_broker_trace=[],
        tasks=[],
    )

    assert any(event.event_type == DynamicEventType.COVERAGE_SHALLOW for event in events)

