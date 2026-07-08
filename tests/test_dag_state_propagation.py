import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver

from open_deep_research.dag.task_schema import DAGPlan, TaskOutput
from open_deep_research.deep_researcher import (
    deep_researcher_builder,
    final_report_generation,
    run_dag_research_supervisor,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def load_sample_plan() -> DAGPlan:
    return DAGPlan.model_validate(
        json.loads((EXAMPLES_DIR / "dag_plan_sample.json").read_text(encoding="utf-8"))
    )


@pytest.mark.asyncio
async def test_dag_supervisor_returns_state_fields(tmp_path, monkeypatch):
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

    state = {"research_brief": "Test brief", "supervisor_messages": []}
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
    assert "notes" in result
    assert isinstance(result["notes"], list)
    assert len(result["notes"]) > 0
    assert "[DAG_AGGREGATED_CONTEXT_BEGIN]" in result["notes"][0]
    assert "raw_notes" in result
    assert isinstance(result["raw_notes"], list)
    assert len(result["raw_notes"]) > 0
    assert result["dag_enabled"] is True
    assert result["dag_plan"]
    assert result["dag_task_outputs"]
    assert result["dag_execution_summary"]
    assert result["dag_final_context"]


@pytest.mark.asyncio
async def test_final_report_generation_receives_dag_notes():
    state = {
        "messages": [HumanMessage(content="请生成报告")],
        "research_brief": "Test DAG brief",
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\nDAG result here\n[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "raw_notes": ["raw task note"],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG result here",
    }
    config = {
        "configurable": {
            "final_report_model": "openai:gpt-4.1",
            "final_report_model_max_tokens": 1000,
        }
    }

    class DummyFinalModel:
        async def ainvoke(self, messages):
            del messages
            return AIMessage(content="dummy final report")

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(state, config)

    assert result is not None
    assert result["final_report"] == "dummy final report"
    assert "[DAG_AGGREGATED_CONTEXT_BEGIN]" in "\n".join(state["notes"])


@pytest.mark.asyncio
async def test_research_supervisor_subgraph_merges_dag_fields_into_parent_state(
    tmp_path, monkeypatch
):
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

    class DummyBriefModel:
        def with_structured_output(self, schema, **kwargs):
            del schema, kwargs
            return self

        def with_retry(self, stop_after_attempt):
            del stop_after_attempt
            return self

        async def ainvoke(self, messages):
            del messages
            return type("DummyBrief", (), {"research_brief": "Mock DAG brief"})()

    class DummyFinalModel:
        async def ainvoke(self, messages):
            del messages
            return AIMessage(content="final report from dag")

    monkeypatch.setattr(
        "open_deep_research.deep_researcher.generate_dag_plan",
        fake_generate_dag_plan,
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher._run_dag_research_task",
        fake_run_task,
    )

    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    config = {
        "configurable": {
            "thread_id": "dag-state-test",
            "allow_clarification": False,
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
            "final_report_model": "openai:gpt-4.1",
            "final_report_model_max_tokens": 1000,
            "max_structured_output_retries": 1,
        }
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        side_effect=[DummyBriefModel(), DummyFinalModel()],
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        final_state = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "test question"}]},
            config,
        )

    assert final_state.get("dag_enabled") is True
    assert final_state.get("dag_plan")
    assert final_state.get("dag_task_outputs")
    assert final_state.get("dag_execution_summary")
    assert final_state.get("dag_final_context")
    assert len(final_state.get("notes", [])) == 0
    assert final_state.get("final_report") == "final report from dag"
