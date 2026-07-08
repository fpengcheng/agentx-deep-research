import json

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan
from open_deep_research.dag import DAGPlan, ResearchTask, TaskOutput, aggregate_dag_results
from open_deep_research.dag.trace_logger import DAGTraceLogger
from open_deep_research.dynamic_dag import run_dynamic_research_dag
from open_deep_research.evidence import EvidenceStore


def _dag_plan():
    return DAGPlan.model_validate(
        {
            "plan_id": "plan",
            "user_goal": "goal",
            "planning_rationale": "test",
            "tasks": [
                {
                    "task_id": "T1",
                    "title": "Initial",
                    "task_type": "research",
                    "objective": "Find evidence",
                    "query": "evidence",
                    "dependencies": [],
                    "dependency_reason": "root",
                    "expected_output": {"summary": "summary"},
                    "priority": "high",
                    "coverage_ids": ["COV_001"],
                    "preferred_source_families": ["web"],
                },
                {
                    "task_id": "T_SYN",
                    "title": "Synthesis",
                    "task_type": "synthesis",
                    "objective": "Synthesize",
                    "query": "synthesize",
                    "dependencies": ["T1"],
                    "dependency_reason": "synthesis",
                    "expected_output": {"summary": "summary"},
                    "priority": "high",
                    "coverage_ids": ["COV_001"],
                    "preferred_source_families": [],
                },
            ],
        }
    )


def _coverage_plan():
    return CoveragePlan(
        plan_id="cov",
        research_brief="brief",
        planning_rationale="test",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Need credible evidence",
                category="evidence",
                priority="high",
                expected_evidence_type="web",
                required_source_families=["web"],
                assigned_task_ids=["T1"],
            )
        ],
    )


@pytest.mark.asyncio
async def test_dynamic_missing_coverage_creates_gap_task_and_tags_evidence(tmp_path):
    config = Configuration(
        evidence_store_path=str(tmp_path / "evidence.db"),
        dag_trace_dir=str(tmp_path),
        max_dynamic_revisions=1,
        enable_gap_repair=False,
    )
    store = EvidenceStore(config.evidence_store_path)
    initial_task = ResearchTask(
        task_id="T1",
        title="Initial",
        task_type="research",
        objective="Find evidence",
        query="evidence",
        coverage_ids=["COV_001"],
    )
    initial_task.result = TaskOutput(
        task_id="T1",
        task_type="research",
        status="SUCCESS",
        summary="No usable evidence found.",
        retrieval_status="failed",
        coverage_ids=["COV_001"],
        evidence_quality="none",
    )
    initial_tasks = [initial_task]
    aggregated = aggregate_dag_results(initial_tasks)

    async def runner(task, parent_outputs, runnable_config):
        del parent_outputs, runnable_config
        evidence_id = store.add_evidence(
            task_id=task.task_id,
            query=task.query,
            source_url="https://example.com/evidence",
            title="Evidence",
            chunk_text="Useful evidence for the coverage item.",
            summary="Useful evidence.",
            search_provider="web",
            retrieval_status="success",
            evidence_quality="high",
            evidence_quality_reason="test",
            is_external_source=True,
            selected_stage="dynamic_gap_repair",
            selected_for_writer=True,
            embedding_path="mock",
            score=1.0,
            metadata={"coverage_ids": ["COV_001"], "source_family": "web"},
        )
        selected = store.get_by_ids([evidence_id])
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary="Found evidence.",
            retrieval_status="success",
            search_provider="web",
            source_count=1,
            effective_source_count=1,
            evidence_ids=[evidence_id],
            coverage_ids=["COV_001"],
            evidence_quality="high",
            metadata={"selected_evidence": selected, "retrieval_broker_trace": {}},
        )

    result = await run_dynamic_research_dag(
        dag_plan=_dag_plan(),
        coverage_plan=_coverage_plan(),
        executed_tasks=initial_tasks,
        aggregated_results=aggregated,
        configurable=config,
        config={"configurable": {"thread_id": "dynamic-test"}},
        task_runner=runner,
        trace_logger=DAGTraceLogger(str(tmp_path)),
        dag_issues=[],
    )

    assert any(task.task_id.startswith("T_GAP_") for task in result.executed_tasks)
    dynamic_rows = store.search_by_task("T_GAP_001")
    assert dynamic_rows
    metadata = dynamic_rows[0]["metadata"]
    assert metadata["repair_revision_id"] == "DAG_REV_001"
    assert metadata["generated_by_task_id"] == "T_GAP_001"
    assert metadata["generated_by_dynamic_event_id"] == "DYN_EVT_001"
    assert (tmp_path / "dynamic_task_plan.json").exists()
    dynamic_plan = json.loads((tmp_path / "dynamic_task_plan.json").read_text())
    assert dynamic_plan["final_revision_id"] == "DAG_REV_001"

