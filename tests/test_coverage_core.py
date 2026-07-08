import json
from pathlib import Path

import pytest

from open_deep_research.coverage import (
    attach_coverage_to_dag_plan,
    build_coverage_trace,
)
from open_deep_research.coverage.schemas import (
    CoverageItem,
    CoveragePlan,
    CoveragePriority,
)
from open_deep_research.dag.task_schema import DAGPlan, TaskOutput
from open_deep_research.deep_researcher import run_dag_research_supervisor

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def load_sample_plan() -> DAGPlan:
    return DAGPlan.model_validate(
        json.loads((EXAMPLES_DIR / "dag_plan_sample.json").read_text(encoding="utf-8"))
    )


def build_coverage_plan() -> CoveragePlan:
    return CoveragePlan(
        plan_id="coverage_test",
        research_brief="Research AI coding agents.",
        planning_rationale="Cover the required dimensions explicitly.",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Explain adoption scenarios.",
                category="industry_or_policy",
                priority=CoveragePriority.HIGH,
                expected_evidence_type="external web evidence",
                required_source_families=["web", "memory"],
            ),
            CoverageItem(
                coverage_id="COV_002",
                description="Explain risks and limitations.",
                category="limitation_or_risk",
                priority=CoveragePriority.HIGH,
                expected_evidence_type="external web evidence",
                required_source_families=["web"],
            ),
        ],
    )


def test_attach_coverage_to_dag_plan_assigns_high_priority_items_to_synthesis():
    dag_plan = attach_coverage_to_dag_plan(load_sample_plan(), build_coverage_plan())
    task_map = {task.task_id: task for task in dag_plan.tasks}

    assert task_map["T_SYN"].coverage_ids == ["COV_001", "COV_002"]
    assert any("COV_001" in task.coverage_ids for task in dag_plan.tasks)
    assert any("COV_002" in task.coverage_ids for task in dag_plan.tasks)


def test_build_coverage_trace_marks_high_priority_gaps():
    coverage_plan = build_coverage_plan()
    coverage_plan.coverage_items[0].assigned_task_ids = ["T1"]
    coverage_plan.coverage_items[1].assigned_task_ids = ["T2"]
    trace = build_coverage_trace(
        coverage_plan=coverage_plan,
        task_outputs={
            "T1": {"evidence_quality": "medium"},
            "T2": {"evidence_quality": "none"},
        },
        evidence_rows=[
            {
                "id": 10,
                "task_id": "T1",
                "search_provider_chain": ["local_mock"],
                "evidence_quality": "medium",
            }
        ],
    )

    assert trace.total_items == 2
    assert trace.high_priority_gaps == ["COV_001", "COV_002"]
    assert trace.items[0].evidence_ids == ["E10"]
    assert trace.items[0].status == "weak"
    assert trace.items[1].status == "missing"


def test_build_coverage_trace_marks_contradicted_evidence():
    coverage_plan = build_coverage_plan()
    coverage_plan.coverage_items[0].assigned_task_ids = ["T1"]
    trace = build_coverage_trace(
        coverage_plan=coverage_plan,
        task_outputs={"T1": {"evidence_quality": "high"}},
        evidence_rows=[
            {
                "id": 11,
                "task_id": "T1",
                "search_provider_chain": ["local_mock"],
                "evidence_quality": "high",
                "metadata": {
                    "coverage_ids": ["COV_001"],
                    "contradiction": "Conflicts with E12 on adoption rate.",
                },
            },
            {
                "id": 12,
                "task_id": "T1",
                "search_provider_chain": ["local_mock"],
                "evidence_quality": "high",
                "metadata": {
                    "coverage_ids": ["COV_001"],
                    "contradiction_group": "adoption_rate",
                },
            },
            {
                "id": 13,
                "task_id": "T1",
                "search_provider_chain": ["local_mock"],
                "evidence_quality": "high",
                "metadata": {
                    "coverage_ids": ["COV_001"],
                    "contradiction_group": "adoption_rate",
                },
            },
        ],
    )

    contradicted = trace.items[0]
    assert contradicted.status == "contradicted"
    assert trace.contradicted_items == 1
    assert "COV_001" in trace.high_priority_gaps
    assert contradicted.recommended_action == "research_level_gap_retrieval"
    assert "Conflicts with E12" in contradicted.gap_reason
    assert "adoption_rate" in contradicted.gap_reason


@pytest.mark.asyncio
async def test_dag_supervisor_writes_coverage_artifacts(tmp_path, monkeypatch):
    dag_plan = load_sample_plan()
    coverage_plan = build_coverage_plan()

    async def fake_generate_coverage_plan(*, research_brief, configurable, config):
        del research_brief, configurable, config
        return coverage_plan

    async def fake_generate_dag_plan(*, research_brief, configurable, config, coverage_plan=None):
        del research_brief, configurable, config, coverage_plan
        return dag_plan

    async def fake_run_task(task, parent_outputs, config):
        del parent_outputs, config
        evidence_id = int(task.task_id.removeprefix("T") or "0") if task.task_id != "T_SYN" else 99
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary=f"Summary for {task.task_id}",
            key_findings=[],
            sources=[],
            raw_notes=f"Raw notes for {task.task_id}",
            open_questions=[],
            confidence="medium",
            retrieval_status="success",
            search_provider_chain=["local_mock"],
            evidence_ids=[evidence_id],
            coverage_ids=list(task.coverage_ids),
            evidence_quality="medium",
            metadata={
                "selected_evidence": [
                    {
                        "id": evidence_id,
                        "task_id": task.task_id,
                        "search_provider_chain": ["local_mock"],
                        "source_url": f"https://example.com/{task.task_id}",
                        "title": task.title,
                        "summary": task.objective,
                        "chunk_text": task.objective,
                        "evidence_quality": "medium",
                        "selected_for_writer": True,
                        "metadata": {"coverage_ids": list(task.coverage_ids)},
                    }
                ]
            },
        )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher.generate_coverage_plan",
        fake_generate_coverage_plan,
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher.generate_dag_plan",
        fake_generate_dag_plan,
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher._run_dag_research_task",
        fake_run_task,
    )

    result = await run_dag_research_supervisor(
        {"research_brief": "Test brief", "supervisor_messages": []},
        {
            "configurable": {
                "enable_dag_research_planning": True,
                "enable_coverage_planner": True,
                "enable_coverage_checker": True,
                "max_dag_tasks": 8,
                "max_task_retries": 1,
                "max_dag_concurrency": 3,
                "max_concurrent_research_units": 3,
                "dag_global_timeout": 30,
                "dag_trace_dir": str(tmp_path),
                "evidence_store_path": str(tmp_path / "evidence.db"),
                "research_model": "openai:gpt-4.1",
                "research_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
            }
        },
    )

    assert result is not None
    assert result["coverage_plan"]["plan_id"] == "coverage_test"
    assert result["coverage_trace"]["total_items"] == 2
    assert result["dag_plan"]["coverage_plan_id"] == "coverage_test"
    assert (tmp_path / "coverage_plan.json").exists()
    assert (tmp_path / "coverage_trace.json").exists()
