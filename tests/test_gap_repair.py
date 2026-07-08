import json
from pathlib import Path

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import (
    CoverageTrace,
    CoverageTraceItem,
)
from open_deep_research.dag.task_schema import DAGPlan, TaskOutput
from open_deep_research.deep_researcher import run_dag_research_supervisor
from open_deep_research.gap_repair import run_gap_repair

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def load_sample_plan() -> DAGPlan:
    return DAGPlan.model_validate(
        json.loads((EXAMPLES_DIR / "dag_plan_sample.json").read_text(encoding="utf-8"))
    )


def build_missing_trace() -> CoverageTrace:
    return CoverageTrace(
        plan_id="coverage_test",
        total_items=1,
        covered_items=0,
        weak_items=0,
        missing_items=1,
        contradicted_items=0,
        high_priority_gaps=["COV_001"],
        items=[
            CoverageTraceItem(
                coverage_id="COV_001",
                description="Explain AI coding agent risks.",
                category="limitation_or_risk",
                priority="high",
                status="missing",
                assigned_task_ids=["T1"],
                evidence_ids=[],
                source_families=[],
                evidence_quality="none",
                gap_reason="No linked evidence.",
                recommended_action="research_level_gap_retrieval",
            )
        ],
    )


@pytest.mark.asyncio
async def test_gap_repair_writes_new_evidence(tmp_path):
    summary = await run_gap_repair(
        coverage_trace=build_missing_trace(),
        configurable=Configuration(
            evidence_store_path=str(tmp_path / "evidence.db"),
            search_provider_chain=["local_mock"],
            search_provider_fallbacks=[],
            gap_repair_source_families=["web"],
            max_results_per_source_family=3,
            max_gap_repair_items=2,
            max_gap_repair_rounds=1,
            embedding_provider="mock",
            embedding_model="mock",
        ),
        config={"configurable": {"thread_id": "gap-repair-test"}},
    )

    assert summary.attempted_repairs == 1
    assert summary.successful_repairs == 1
    assert summary.new_evidence_count == 3
    assert summary.records[0].repair_task.coverage_id == "COV_001"
    assert summary.records[0].retrieval_broker_trace["actual_source_families"] == ["web"]


@pytest.mark.asyncio
async def test_dag_supervisor_runs_gap_repair_artifacts(tmp_path, monkeypatch):
    from tests.test_coverage_core import build_coverage_plan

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
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary=f"Summary for {task.task_id}",
            key_findings=[],
            sources=[],
            raw_notes=f"Raw notes for {task.task_id}",
            open_questions=[],
            confidence="low",
            retrieval_status="failed",
            search_provider_chain=["none"],
            coverage_ids=list(task.coverage_ids),
            evidence_quality="none",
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
                "thread_id": "gap-supervisor-test",
                "enable_dag_research_planning": True,
                "enable_coverage_planner": True,
                "enable_coverage_checker": True,
                "enable_gap_repair": True,
                "search_provider_chain": ["local_mock"],
                "gap_repair_source_families": ["web"],
                "max_results_per_source_family": 3,
                "max_gap_repair_items": 2,
                "max_gap_repair_rounds": 1,
                "max_dag_tasks": 8,
                "max_task_retries": 1,
                "max_dag_concurrency": 3,
                "max_concurrent_research_units": 3,
                "dag_global_timeout": 30,
                "dag_trace_dir": str(tmp_path),
                "evidence_store_path": str(tmp_path / "evidence.db"),
                "embedding_provider": "mock",
                "embedding_model": "mock",
                "research_model": "openai:gpt-4.1",
                "research_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
            }
        },
    )

    assert result is not None
    assert result["gap_repair_summary"]["attempted_repairs"] > 0
    assert result["gap_repair_summary"]["new_evidence_count"] > 0
    assert (tmp_path / "gap_retrieval_trace.json").exists()
    assert (tmp_path / "gap_repair_summary.json").exists()
