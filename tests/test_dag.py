import asyncio
import json
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan
from open_deep_research.dag.async_executor import AsyncDAGExecutor
from open_deep_research.dag.dag_builder import DAGBuilder
from open_deep_research.dag.planner import build_fallback_dag_plan, generate_dag_plan
from open_deep_research.dag.result_aggregator import aggregate_dag_results
from open_deep_research.dag.task_schema import (
    DAGPlan,
    KeyFinding,
    ResearchTask,
    SourceReference,
    TaskOutput,
    TaskState,
)
from open_deep_research.dag.trace_logger import DAGTraceLogger
from open_deep_research.deep_researcher import (
    researcher_tools,
    run_dag_research_supervisor,
    supervisor,
    supervisor_tools,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def load_sample_plan() -> DAGPlan:
    sample_path = EXAMPLES_DIR / "dag_plan_sample.json"
    return DAGPlan.model_validate(json.loads(sample_path.read_text(encoding="utf-8")))


def load_plan(filename: str) -> DAGPlan:
    return DAGPlan.model_validate(
        json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8"))
    )


def test_dag_builder_accepts_sample_plan():
    dag_plan = load_sample_plan()
    builder = DAGBuilder(max_tasks=8, max_retries=2)
    runtime_tasks = builder.build_runtime_tasks(dag_plan)

    assert len(runtime_tasks) == 5
    assert runtime_tasks[-1].task_id == "T_SYN"
    assert runtime_tasks[-1].task_type == "synthesis"


def test_fallback_dag_plan_is_executable_and_coverage_bound():
    coverage_plan = CoveragePlan(
        plan_id="coverage-test",
        research_brief="Compare A2A and MCP.",
        planning_rationale="unit",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Explain A2A protocol architecture and purpose.",
                category="architecture",
                priority="high",
                expected_evidence_type="official docs",
            ),
            CoverageItem(
                coverage_id="COV_002",
                description="Compare A2A with Model Context Protocol.",
                category="comparison",
                priority="high",
                expected_evidence_type="official docs",
            ),
            CoverageItem(
                coverage_id="COV_003",
                description="Assess practical implications and limitations.",
                category="analysis",
                priority="medium",
                expected_evidence_type="technical analysis",
            ),
        ],
    )

    dag_plan = build_fallback_dag_plan(
        research_brief="Compare A2A and MCP.",
        configurable=Configuration(
            max_dag_tasks=4,
            retrieval_source_families=["web", "memory"],
            enable_fallback_dag_tasks=False,
        ),
        coverage_plan=coverage_plan,
        failure_reason="planner output length limit",
    )
    runtime_tasks = DAGBuilder(max_tasks=4, max_retries=1).build_runtime_tasks(
        dag_plan,
        coverage_plan=coverage_plan,
    )

    assert dag_plan.plan_id.startswith("dag_fallback_")
    assert [task.task_id for task in dag_plan.tasks] == ["T1", "T2", "T3", "T_SYN"]
    assert dag_plan.fallback_tasks == []
    assert dag_plan.tasks[-1].dependencies == ["T1", "T2", "T3"]
    assert dag_plan.tasks[-1].coverage_ids == ["COV_001", "COV_002", "COV_003"]
    assert len(runtime_tasks) == 4


def test_dag_builder_allows_internal_source_family_only_for_synthesis():
    dag_plan = DAGPlan(
        plan_id="dag-internal-synthesis",
        user_goal="Compare A2A and MCP.",
        planning_rationale="unit",
        tasks=[
            {
                "task_id": "T1",
                "title": "Research A2A",
                "task_type": "research",
                "objective": "Gather evidence about A2A.",
                "query": "A2A protocol",
                "dependencies": [],
                "dependency_reason": "Root task.",
                "expected_output": {"summary": "A2A evidence"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["web"],
            },
            {
                "task_id": "T_SYN",
                "title": "Synthesize",
                "task_type": "synthesis",
                "objective": "Synthesize findings.",
                "query": "internal synthesis",
                "dependencies": ["T1"],
                "dependency_reason": "Requires evidence.",
                "expected_output": {"summary": "Final synthesis"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["internal"],
            },
        ],
    )

    runtime_tasks = DAGBuilder(max_tasks=3, max_retries=1).build_runtime_tasks(dag_plan)

    assert runtime_tasks[-1].task_id == "T_SYN"
    assert runtime_tasks[-1].task_type == "synthesis"
    assert runtime_tasks[-1].preferred_source_families == ["internal"]


def test_dag_builder_rejects_internal_source_family_for_research():
    dag_plan = DAGPlan(
        plan_id="dag-internal-research",
        user_goal="Compare A2A and MCP.",
        planning_rationale="unit",
        tasks=[
            {
                "task_id": "T1",
                "title": "Research A2A",
                "task_type": "research",
                "objective": "Gather evidence about A2A.",
                "query": "A2A protocol",
                "dependencies": [],
                "dependency_reason": "Root task.",
                "expected_output": {"summary": "A2A evidence"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["internal"],
            },
            {
                "task_id": "T_SYN",
                "title": "Synthesize",
                "task_type": "synthesis",
                "objective": "Synthesize findings.",
                "query": "internal synthesis",
                "dependencies": ["T1"],
                "dependency_reason": "Requires evidence.",
                "expected_output": {"summary": "Final synthesis"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["internal"],
            },
        ],
    )

    with pytest.raises(ValueError, match="invalid source families: internal"):
        DAGBuilder(max_tasks=3, max_retries=1).build_runtime_tasks(dag_plan)


def test_dag_builder_normalizes_planner_source_family_aliases():
    dag_plan = DAGPlan(
        plan_id="dag-source-family-aliases",
        user_goal="Compare A2A and MCP.",
        planning_rationale="unit",
        tasks=[
            {
                "task_id": "T1",
                "title": "Research protocol sources",
                "task_type": "research",
                "objective": "Gather protocol evidence.",
                "query": "A2A MCP protocol sources",
                "dependencies": [],
                "dependency_reason": "Root task.",
                "expected_output": {"summary": "Protocol evidence"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": [
                    "web",
                    "memory",
                    "official_documentation",
                    "tech_blogs",
                    "news_articles",
                    "research_papers",
                    "academic_literature",
                    "industry_reports",
                    "benchmark_reports",
                    "expert_opinions",
                ],
            },
            {
                "task_id": "T_SYN",
                "title": "Synthesize",
                "task_type": "synthesis",
                "objective": "Synthesize findings.",
                "query": "internal synthesis",
                "dependencies": ["T1"],
                "dependency_reason": "Requires evidence.",
                "expected_output": {"summary": "Final synthesis"},
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["official_documentation"],
            },
        ],
    )

    runtime_tasks = DAGBuilder(max_tasks=3, max_retries=1).build_runtime_tasks(dag_plan)

    assert runtime_tasks[0].preferred_source_families == [
        "web",
        "memory",
        "official_doc",
        "academic",
    ]
    assert runtime_tasks[-1].preferred_source_families == ["official_doc"]


@pytest.mark.asyncio
async def test_generate_dag_plan_uses_fallback_when_structured_planner_fails(
    monkeypatch,
):
    class FailingPlanner:
        async def ainvoke(self, *_args, **_kwargs):
            raise RuntimeError("Could not parse response content as the length limit was reached")

    monkeypatch.setattr(
        "open_deep_research.dag.planner.build_dag_planner",
        lambda *_args, **_kwargs: FailingPlanner(),
    )

    dag_plan = await generate_dag_plan(
        research_brief="Compare A2A and MCP.",
        configurable=Configuration(
            max_dag_tasks=3,
            retrieval_source_families=["web"],
            enable_fallback_dag_tasks=False,
        ),
        config={"configurable": {}},
        coverage_plan=None,
    )

    assert dag_plan.plan_id.startswith("dag_fallback_")
    assert dag_plan.tasks[-1].task_id == "T_SYN"
    assert len(dag_plan.tasks) <= 3
    assert "Fallback DAG generated" in dag_plan.planning_rationale


def test_trace_logger_writes_task_plan_alias_and_budget_trace(tmp_path):
    dag_plan = load_sample_plan()
    trace_logger = DAGTraceLogger(str(tmp_path))

    trace_logger.write_plan(dag_plan.model_dump(mode="json"))
    trace_logger.write_budget_trace(
        {
            "schema_version": "budget_trace_v1",
            "plan_id": dag_plan.plan_id,
            "budget_policy": {"max_dag_tasks": 8},
            "observed_usage": {"total_tasks": 5},
        }
    )

    assert (tmp_path / "dag_plan.json").exists()
    assert (tmp_path / "task_plan.json").exists()
    assert (tmp_path / "budget_trace.json").exists()
    task_plan = json.loads((tmp_path / "task_plan.json").read_text(encoding="utf-8"))
    assert task_plan["plan_id"] == dag_plan.plan_id


def test_dag_builder_rejects_cycles():
    dag_plan = load_sample_plan()
    dag_plan.tasks[0].dependencies = ["T4"]

    builder = DAGBuilder(max_tasks=8, max_retries=2)
    with pytest.raises(ValueError, match="cycle"):
        builder.build_runtime_tasks(dag_plan)


@pytest.mark.parametrize(
    ("filename", "error_pattern"),
    [
        ("invalid_duplicate_task_id.json", "duplicate"),
        ("invalid_missing_dependency.json", "unknown task"),
        ("invalid_cycle_dependency.json", "cycle"),
        ("invalid_missing_synthesis.json", "T_SYN"),
        ("invalid_too_many_tasks.json", "exceeding max"),
    ],
)
def test_dag_builder_rejects_invalid_examples(filename, error_pattern):
    dag_plan = load_plan(filename)
    builder = DAGBuilder(max_tasks=8, max_retries=2)
    with pytest.raises(ValueError, match=error_pattern):
        builder.build_runtime_tasks(dag_plan)


def test_dag_builder_validates_dynamic_gap_task():
    existing_tasks = [
        ResearchTask(
            task_id="T1",
            title="Initial",
            task_type="research",
            objective="Research",
            query="query",
            coverage_ids=["COV_001"],
        )
    ]
    new_tasks = [
        ResearchTask(
            task_id="T_GAP_001",
            title="Gap repair",
            task_type="gap_repair",
            objective="Repair missing evidence",
            query="gap query",
            dependencies=["T1"],
            coverage_ids=["COV_001"],
            preferred_source_families=["web"],
            parent_task_ids=["T1"],
            triggered_by="DYN_EVT_001",
            dynamic_revision_id="DAG_REV_001",
        )
    ]

    validation = DAGBuilder(max_tasks=8, max_retries=2).validate_dynamic_runtime_tasks(
        existing_tasks=existing_tasks,
        new_tasks=new_tasks,
        valid_coverage_ids={"COV_001"},
        max_total_tasks=3,
        max_dynamic_tasks=1,
    )

    assert validation["ok"] is True


@pytest.mark.asyncio
async def test_async_executor_uses_external_parent_outputs_for_dynamic_task(tmp_path):
    parent_output = TaskOutput(
        task_id="T1",
        task_type="research",
        status="SUCCESS",
        summary="Parent summary",
        coverage_ids=["COV_001"],
    )
    dynamic_task = ResearchTask(
        task_id="T_GAP_001",
        title="Gap repair",
        task_type="gap_repair",
        objective="Repair missing evidence",
        query="gap query",
        dependencies=["T1"],
        coverage_ids=["COV_001"],
        preferred_source_families=["web"],
        parent_task_ids=["T1"],
        triggered_by="DYN_EVT_001",
        dynamic_revision_id="DAG_REV_001",
    )

    async def runner(task, parent_outputs):
        assert parent_outputs["T1"].summary == "Parent summary"
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary="Gap repaired",
            coverage_ids=list(task.coverage_ids),
        )

    executor = AsyncDAGExecutor(
        plan_id="plan:DAG_REV_001",
        tasks=[dynamic_task],
        runner=runner,
        max_concurrency=1,
        global_timeout=30,
        trace_logger=DAGTraceLogger(str(tmp_path)),
        completed_parent_outputs={"T1": parent_output},
    )

    executed = await executor.execute()

    assert executed[0].state == TaskState.SUCCESS


@pytest.mark.asyncio
async def test_async_executor_runs_dependencies_and_synthesis(tmp_path):
    dag_plan = load_sample_plan()
    runtime_tasks = DAGBuilder(max_tasks=8, max_retries=2).build_runtime_tasks(dag_plan)
    trace_logger = DAGTraceLogger(str(tmp_path))
    call_order: list[str] = []

    async def runner(task, parent_outputs):
        await asyncio.sleep(0.01)
        call_order.append(task.task_id)
        assert all(output is not None for output in parent_outputs.values())
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary=f"Summary for {task.task_id}",
            key_findings=[
                KeyFinding(
                    finding=f"Finding for {task.task_id}",
                    evidence=f"Evidence for {task.task_id}",
                    source_hint=f"Source for {task.task_id}",
                )
            ],
            sources=[
                SourceReference(
                    title=f"Source {task.task_id}",
                    url=f"https://example.com/{task.task_id}",
                    snippet="",
                )
            ],
            raw_notes=f"Raw notes for {task.task_id}",
            open_questions=[],
            confidence="medium",
            retrieval_status="success",
            evidence_ids=[len(call_order)],
            evidence_quality="high",
            metadata={
                "retrieval_broker_trace": {
                    "actual_source_families": ["web", "memory"],
                    "memory_recall": {"recall_status": "used"},
                }
            },
        )

    executor = AsyncDAGExecutor(
        plan_id=dag_plan.plan_id,
        tasks=runtime_tasks,
        runner=runner,
        max_concurrency=3,
        global_timeout=30,
        trace_logger=trace_logger,
        issues=[],
    )
    executed_tasks = await executor.execute()
    task_map = {task.task_id: task for task in executed_tasks}

    assert task_map["T1"].state == TaskState.SUCCESS
    assert task_map["T2"].state == TaskState.SUCCESS
    assert task_map["T3"].state == TaskState.SUCCESS
    assert task_map["T4"].state == TaskState.SUCCESS
    assert task_map["T_SYN"].state == TaskState.SUCCESS
    assert task_map["T_SYN"].result.retrieval_status == "not_applicable"
    assert task_map["T_SYN"].result.search_provider == "internal_synthesis"
    assert len(task_map["T_SYN"].result.key_findings) == 4
    assert len(task_map["T_SYN"].result.sources) == 4
    assert task_map["T_SYN"].result.evidence_ids == [1, 2, 3, 4]
    assert "Raw notes for T1" in task_map["T_SYN"].result.raw_notes
    assert task_map["T_SYN"].result.evidence_quality == "high"
    assert call_order.index("T4") > max(
        call_order.index("T1"), call_order.index("T2"), call_order.index("T3")
    )
    trace_logger.write_task_trace()
    trace = json.loads((Path(tmp_path) / "dag_task_trace.json").read_text(encoding="utf-8"))
    new_states = {event["new_state"] for event in trace}
    assert {"READY", "RUNNING", "SUCCESS"}.issubset(new_states)
    t1_success = next(
        event
        for event in trace
        if event["task_id"] == "T1" and event["new_state"] == "SUCCESS"
    )
    assert t1_success["source_families"] == ["web", "memory"]
    assert t1_success["retrieval_status"] == "success"
    assert t1_success["memory_recall_status"] == "used"
    t_syn_success = next(
        event
        for event in trace
        if event["task_id"] == "T_SYN" and event["new_state"] == "SUCCESS"
    )
    assert t_syn_success["retrieval_status"] == "not_applicable"
    aggregated = aggregate_dag_results(executed_tasks)
    assert "T_SYN" not in aggregated["evidence_summary"]["failed_retrieval_tasks"]


@pytest.mark.asyncio
async def test_async_executor_degrades_failed_task(tmp_path):
    dag_plan = load_sample_plan()
    runtime_tasks = DAGBuilder(max_tasks=8, max_retries=1).build_runtime_tasks(dag_plan)
    trace_logger = DAGTraceLogger(str(tmp_path))

    async def runner(task, parent_outputs):
        del parent_outputs
        if task.task_id == "T2":
            raise RuntimeError("mock failure")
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
        )

    executor = AsyncDAGExecutor(
        plan_id=dag_plan.plan_id,
        tasks=runtime_tasks,
        runner=runner,
        max_concurrency=3,
        global_timeout=30,
        trace_logger=trace_logger,
        issues=[],
    )
    executed_tasks = await executor.execute()
    task_map = {task.task_id: task for task in executed_tasks}

    assert task_map["T2"].state == TaskState.DEGRADED
    assert task_map["T4"].state == TaskState.SUCCESS
    assert task_map["T_SYN"].state in {TaskState.SUCCESS, TaskState.FORCED_SYNTHESIS}


@pytest.mark.asyncio
async def test_async_executor_forced_synthesis_timeout(tmp_path):
    dag_plan = load_sample_plan()
    runtime_tasks = DAGBuilder(max_tasks=8, max_retries=0).build_runtime_tasks(dag_plan)
    trace_logger = DAGTraceLogger(str(tmp_path))

    async def runner(task, parent_outputs):
        del parent_outputs
        await asyncio.sleep(1.5)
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
        )

    executor = AsyncDAGExecutor(
        plan_id=dag_plan.plan_id,
        tasks=runtime_tasks,
        runner=runner,
        max_concurrency=1,
        global_timeout=1,
        trace_logger=trace_logger,
        issues=[],
    )
    executed_tasks = await executor.execute()
    task_map = {task.task_id: task for task in executed_tasks}

    assert task_map["T_SYN"].state == TaskState.FORCED_SYNTHESIS
    assert any(
        task.state == TaskState.SKIPPED
        for task in executed_tasks
        if task.task_id != "T_SYN"
    )


@pytest.mark.asyncio
async def test_parent_context_injection(tmp_path):
    dag_plan = load_sample_plan()
    runtime_tasks = DAGBuilder(max_tasks=8, max_retries=1).build_runtime_tasks(dag_plan)
    trace_logger = DAGTraceLogger(str(tmp_path))
    captured_parent_context = {"value": None}

    async def runner(task, parent_outputs):
        if task.task_id == "T4":
            captured_parent_context["value"] = task.parent_context
            assert set(parent_outputs.keys()) == {"T1", "T2", "T3"}
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary=f"Summary for {task.task_id}",
            key_findings=[],
            sources=[],
            raw_notes=f"[1] Example Source: https://example.com/{task.task_id}\nRaw notes for {task.task_id}",
            open_questions=[],
            confidence="medium",
        )

    executor = AsyncDAGExecutor(
        plan_id=dag_plan.plan_id,
        tasks=runtime_tasks,
        runner=runner,
        max_concurrency=3,
        global_timeout=30,
        trace_logger=trace_logger,
        issues=[],
    )
    await executor.execute()
    assert captured_parent_context["value"] is not None
    assert "[T1] Summary:" in captured_parent_context["value"]
    assert "[T2] Summary:" in captured_parent_context["value"]
    assert "[T3] Summary:" in captured_parent_context["value"]


def test_aggregate_dag_results():
    dag_plan = load_sample_plan()
    runtime_tasks = DAGBuilder(max_tasks=8, max_retries=2).build_runtime_tasks(dag_plan)
    for index, task in enumerate(runtime_tasks):
        task.state = TaskState.SUCCESS
        shared_evidence_id = 101 if task.task_id in {"T1", "T2"} else 100 + index
        shared_chunk_id = "CHUNK_SHARED" if task.task_id in {"T1", "T2"} else f"CHUNK_{task.task_id}"
        task.result = TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status="SUCCESS",
            summary=f"Summary for {task.task_id}",
            key_findings=[],
            sources=[],
            raw_notes=f"Raw notes for {task.task_id}",
            open_questions=[],
            confidence="medium",
            metadata={
                "compression_trace": {
                    "compressed_count": 1,
                },
                "chunk_compression_trace": {
                    "selected_chunk_ids": [shared_chunk_id],
                    "compression_funnel_trace": {
                        "retrieved": {"count": 2, "chunk_ids": [shared_chunk_id, f"DROP_{task.task_id}"]},
                        "after_source_gate": {"count": 2, "chunk_ids": [shared_chunk_id, f"DROP_{task.task_id}"]},
                        "after_writer_limits": {"count": 1, "chunk_ids": [shared_chunk_id]},
                    },
                },
                "selected_evidence": [
                    {
                        "id": shared_evidence_id,
                        "chunk_id": shared_chunk_id,
                        "chunk_text": f"Evidence for {task.task_id}",
                        "title": "Task evidence",
                        "source_url": "https://example.com/evidence",
                    }
                ],
                "cited_chunk_count": 1 if task.task_id == "T1" else 0,
                "claim_bound_chunk_count": 1 if task.task_id == "T1" else 0,
                "coverage_gap_before": ["COV_GAP"] if task.task_id == "T1" else [],
                "coverage_gap_after": [],
            },
        )

    aggregated = aggregate_dag_results(runtime_tasks)
    assert aggregated["notes"]
    assert aggregated["raw_notes"]
    assert "T_SYN" in aggregated["task_outputs"]
    assert aggregated["execution_summary"]["total_tasks"] == 5
    assert {
        entry["trace_type"] for entry in aggregated["compression_trace"]
    } == {"evidence_compression", "chunk_compression_funnel"}
    assert any(
        entry.get("compression_funnel_trace", {}).get("retrieved", {}).get("count") == 2
        for entry in aggregated["compression_trace"]
    )
    task_trace = aggregated["task_evidence_trace"]
    t1_trace = next(row for row in task_trace if row["task_id"] == "T1")
    t2_trace = next(row for row in task_trace if row["task_id"] == "T2")
    assert t1_trace["retrieved_chunk_count"] == 2
    assert t1_trace["eligible_chunk_count"] == 2
    assert t1_trace["writer_selected_chunk_count"] == 1
    assert t1_trace["cited_chunk_count"] == 1
    assert t1_trace["claim_bound_chunk_count"] == 1
    assert t1_trace["coverage_gap_before"] == ["COV_GAP"]
    assert t1_trace["duplicate_with_tasks"] == ["T2"]
    assert t2_trace["duplicate_with_tasks"] == ["T1"]
    task_metrics = aggregated["task_evidence_metrics"]
    assert task_metrics["task_count"] == 4
    assert task_metrics["retrieved_chunks_per_task"] == 2.0
    assert task_metrics["selected_chunks_per_task"] == 1.0
    assert task_metrics["task_evidence_precision"] == 0.5
    assert task_metrics["coverage_gap_count_before_repair"] == 1
    assert task_metrics["coverage_gap_count_after_repair"] == 0
    assert task_metrics["duplicate_task_ratio"] == 0.5


@pytest.mark.asyncio
async def test_dag_switch_disabled_keeps_original_supervisor_path():
    config = {
        "configurable": {
            "enable_dag_research_planning": False,
            "research_model": "openai:gpt-4.1",
            "research_model_max_tokens": 1000,
            "max_structured_output_retries": 1,
        }
    }
    state = {
        "supervisor_messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "brief"},
        ],
        "research_brief": "brief",
        "research_iterations": 0,
    }

    class DummyModel:
        def bind_tools(self, tools):
            del tools
            return self

        def with_retry(self, stop_after_attempt):
            del stop_after_attempt
            return self

        async def ainvoke(self, messages):
            del messages
            return type("DummyResponse", (), {"tool_calls": []})()

    from unittest.mock import patch

    with patch("open_deep_research.deep_researcher.build_chat_model", return_value=DummyModel()), \
         patch("open_deep_research.deep_researcher.get_api_key_for_model", return_value="test-key"):
        result = await supervisor(state, config)
    assert result.goto == "supervisor_tools"


@pytest.mark.asyncio
async def test_supervisor_tools_handles_messages_without_tool_calls():
    config = {
        "configurable": {
            "enable_dag_research_planning": False,
            "research_model": "openai:gpt-4.1",
            "research_model_max_tokens": 1000,
        }
    }
    state = {
        "supervisor_messages": [HumanMessage(content="brief")],
        "research_brief": "brief",
        "research_iterations": 0,
    }

    result = await supervisor_tools(state, config)

    assert result.goto == "__end__"
    assert result.update["research_brief"] == "brief"


@pytest.mark.asyncio
async def test_researcher_tools_handles_messages_without_tool_calls():
    config = {
        "configurable": {
            "research_model": "openai:gpt-4.1",
            "research_model_max_tokens": 1000,
        }
    }
    state = {
        "researcher_messages": [HumanMessage(content="research topic")],
        "tool_call_iterations": 0,
    }

    result = await researcher_tools(state, config)

    assert result.goto == "compress_research"


@pytest.mark.asyncio
async def test_dag_switch_enabled_runs_dag_supervisor(monkeypatch, tmp_path):
    dag_plan = load_sample_plan()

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
            confidence="medium",
        )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher.generate_dag_plan",
        fake_generate_dag_plan,
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher._run_dag_research_task",
        fake_run_task,
    )

    state = {
        "research_brief": "Test brief",
        "supervisor_messages": [],
    }
    config = {
        "configurable": {
            "enable_dag_research_planning": True,
            "enable_coverage_planner": False,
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
    }

    result = await run_dag_research_supervisor(state, config)
    assert result is not None
    assert result["dag_plan"]["plan_id"] == dag_plan.plan_id
    assert "T_SYN" in result["dag_task_outputs"]
    assert result["dag_execution_summary"]["total_tasks"] == 5
    assert "task_evidence_trace" in result
    assert "task_evidence_metrics" in result
    assert result["task_evidence_metrics"]["task_count"] == 4
    assert (Path(tmp_path) / "dag_plan.json").exists()
    assert (Path(tmp_path) / "dag_task_trace.json").exists()
    assert (Path(tmp_path) / "dag_execution_summary.json").exists()
    assert (Path(tmp_path) / "task_evidence_trace.json").exists()
    assert (Path(tmp_path) / "task_evidence_metrics.json").exists()


@pytest.mark.asyncio
async def test_trace_logger_writes_summary_files(tmp_path):
    logger = DAGTraceLogger(str(tmp_path))
    logger.write_plan({"plan_id": "p1", "tasks": []})
    logger.log_transition(
        plan_id="p1",
        task_id="T1",
        task_type="research",
        old_state="PENDING",
        new_state="READY",
        dependencies=[],
        retry_count=0,
        message="dependencies satisfied",
    )
    logger.write_task_trace()
    logger.write_execution_summary({"completed": 1, "degraded": 0, "skipped": 0, "timeout": 0})

    assert (Path(tmp_path) / "dag_plan.json").exists()
    assert (Path(tmp_path) / "dag_task_trace.json").exists()
    assert (Path(tmp_path) / "dag_execution_summary.json").exists()
