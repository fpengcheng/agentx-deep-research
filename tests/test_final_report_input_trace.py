import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from open_deep_research.deep_researcher import final_report_generation


class DummyFinalModel:
    last_messages = None

    async def ainvoke(self, messages):
        type(self).last_messages = messages
        return AIMessage(
            content="dummy final report",
            response_metadata={
                "token_usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                }
            },
        )


def build_config(tmp_path: Path) -> dict:
    return {
        "configurable": {
            "final_report_model": "openai:gpt-4.1",
            "final_report_model_max_tokens": 1000,
            "dag_trace_dir": str(tmp_path),
        }
    }


@pytest.mark.asyncio
async def test_final_report_generation_preserves_dag_input_findings(tmp_path):
    state = {
        "messages": [HumanMessage(content="请生成报告")],
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\nDAG context here\n[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "raw_notes": ["raw note"],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG context here",
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(state, build_config(tmp_path))

    assert result.get("notes") == {"type": "override", "value": []}
    assert result.get("final_report_input_notes") == state["notes"]
    assert result.get("final_report_input_findings")
    assert "[DAG_AGGREGATED_CONTEXT_BEGIN]" in result["final_report_input_findings"]
    assert result["final_report_used_dag_context"] is True
    assert result["final_report_input_source"] == "dag"

    trace_file = tmp_path / "final_report_input_findings.md"
    assert trace_file.exists()
    trace_content = trace_file.read_text(encoding="utf-8")
    assert "Input source: dag" in trace_content
    assert "Used DAG context: true" in trace_content
    prompt = DummyFinalModel.last_messages[0].content
    assert "Write one substantial section for each major coverage item" in prompt
    assert "Do not collapse covered items into a short summary" in prompt


@pytest.mark.asyncio
async def test_final_report_generation_preserves_baseline_input_findings(tmp_path):
    state = {
        "messages": [HumanMessage(content="generate report")],
        "notes": ["baseline research note"],
        "raw_notes": ["baseline raw note"],
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(state, build_config(tmp_path))

    assert result.get("notes") == {"type": "override", "value": []}
    assert result.get("final_report_input_findings")
    assert "baseline research note" in result["final_report_input_findings"]
    assert result["final_report_used_dag_context"] is False
    assert result["final_report_input_source"] == "baseline"
    manifest = json.loads((tmp_path / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["pipeline_version"] == "baseline_non_dag"
    assert manifest["run_id"] == "baseline_non_dag"
    usage_trace = json.loads(
        (tmp_path / "model_usage_trace.json").read_text(encoding="utf-8")
    )
    assert usage_trace["schema_version"] == "model_usage_trace_v1"
    assert usage_trace["calls"][0]["call_type"] == "final_report_generation"
    assert usage_trace["totals"]["total_tokens"] == 18
    assert usage_trace["cost"]["status"] == "token_usage_recorded_no_price"
    artifact_names = {artifact["name"]: artifact for artifact in manifest["artifacts"]}
    assert artifact_names["model_usage_trace.json"]["status"] == "present"


@pytest.mark.asyncio
async def test_final_report_generation_marks_unknown_when_notes_empty(tmp_path):
    state = {
        "messages": [HumanMessage(content="generate report")],
        "notes": [],
        "raw_notes": [],
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(state, build_config(tmp_path))

    assert result.get("final_report_input_findings") == ""
    assert result["final_report_used_dag_context"] is False
    assert result["final_report_input_source"] == "unknown"
