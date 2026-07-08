from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan
from open_deep_research.dag import DAGBuilder, ResearchTask
from open_deep_research.dynamic_dag.revision_validator import validate_revision
from open_deep_research.dynamic_dag.schemas import DAGRevision, utc_now


def _coverage_plan():
    return CoveragePlan(
        plan_id="cov",
        research_brief="brief",
        planning_rationale="test",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Need evidence",
                category="evidence",
                priority="high",
                expected_evidence_type="web",
                assigned_task_ids=["T1"],
            )
        ],
    )


def _dynamic_task(task_id="T_GAP_001", dependencies=None):
    return ResearchTask(
        task_id=task_id,
        title="Gap",
        task_type="gap_repair",
        objective="Repair",
        query="repair query",
        dependencies=dependencies or ["T1"],
        coverage_ids=["COV_001"],
        preferred_source_families=["web"],
        parent_task_ids=["T1"],
        triggered_by="DYN_EVT_001",
        dynamic_revision_id="DAG_REV_001",
    )


def test_dynamic_task_validation_accepts_gap_task():
    existing = [
        ResearchTask(
            task_id="T1",
            title="Initial",
            task_type="research",
            objective="Research",
            query="query",
            coverage_ids=["COV_001"],
        )
    ]

    result = DAGBuilder().validate_dynamic_runtime_tasks(
        existing_tasks=existing,
        new_tasks=[_dynamic_task()],
        valid_coverage_ids={"COV_001"},
        max_total_tasks=3,
        max_dynamic_tasks=1,
    )

    assert result["ok"] is True


def test_dynamic_revision_rejects_duplicate_task_id():
    existing = [_dynamic_task(task_id="T_GAP_001", dependencies=[])]
    revision = DAGRevision(
        revision_id="DAG_REV_001",
        parent_revision_id="DAG_REV_000",
        trigger_events=[],
        actions=[],
        reason="test",
        created_at=utc_now(),
        budget_impact={},
    )
    revision.actions = [
        type(
            "Action",
            (),
            {"new_tasks": [_dynamic_task(task_id="T_GAP_001")]},
        )()
    ]

    result = validate_revision(
        revision=revision,
        existing_tasks=existing,
        coverage_plan=_coverage_plan(),
        configurable=Configuration(),
        dynamic_tasks_created=0,
    )

    assert result["ok"] is False
    assert result["duplicate_task"] is True


def test_dynamic_revision_rejects_cycle():
    existing = [
        ResearchTask(
            task_id="T1",
            title="Initial",
            task_type="research",
            objective="Research",
            query="query",
            dependencies=["T_GAP_001"],
            coverage_ids=["COV_001"],
        )
    ]
    result = DAGBuilder().validate_dynamic_runtime_tasks(
        existing_tasks=existing,
        new_tasks=[_dynamic_task(dependencies=["T1"])],
        valid_coverage_ids={"COV_001"},
        max_total_tasks=3,
        max_dynamic_tasks=1,
    )

    assert result["ok"] is False
    assert result["cycle_detected"] is True
