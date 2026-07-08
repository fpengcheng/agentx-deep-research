import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from open_deep_research.coverage.schemas import CoverageTrace, CoverageTraceItem
from open_deep_research.dag.task_schema import DAGPlan, TaskOutput
from open_deep_research.deep_researcher import (
    final_report_generation,
    run_dag_research_supervisor,
)
from open_deep_research.synthesis import build_synthesis_result
from open_deep_research.writer import (
    build_coverage_aware_writer_inputs,
    render_coverage_aware_findings,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


class DummyFinalModel:
    async def ainvoke(self, messages):
        self.messages = messages
        return AIMessage(content="coverage aware final report")


class SlowFinalModel:
    async def ainvoke(self, messages):
        del messages
        await asyncio.sleep(0.05)
        return AIMessage(content="slow final report")


def load_sample_plan() -> DAGPlan:
    return DAGPlan.model_validate(
        json.loads((EXAMPLES_DIR / "dag_plan_sample.json").read_text(encoding="utf-8"))
    )


def build_trace() -> CoverageTrace:
    return CoverageTrace(
        plan_id="coverage_test",
        total_items=2,
        covered_items=1,
        weak_items=1,
        missing_items=0,
        contradicted_items=0,
        high_priority_gaps=["COV_002"],
        items=[
            CoverageTraceItem(
                coverage_id="COV_001",
                description="Explain adoption scenarios.",
                category="industry_or_policy",
                priority="high",
                status="covered",
                assigned_task_ids=["T1"],
                evidence_ids=["E1", "E2"],
                source_families=["web"],
                evidence_quality="high",
            ),
            CoverageTraceItem(
                coverage_id="COV_002",
                description="Explain risks.",
                category="limitation_or_risk",
                priority="high",
                status="weak",
                assigned_task_ids=["T2"],
                evidence_ids=["E3"],
                source_families=["web"],
                evidence_quality="low",
                gap_reason="Only one source supports this risk.",
                recommended_action="research_level_gap_retrieval",
            ),
        ],
    )


def test_synthesis_and_writer_inputs_include_limitations():
    trace = build_trace()
    synthesis = build_synthesis_result(
        coverage_trace=trace,
        task_outputs={
            "T1": {"summary": "Adoption is strongest in review workflows."},
            "T2": {"summary": "Risks include hallucinated code."},
        },
        gap_repair_summary={"new_evidence_count": 1, "records": []},
    )
    findings = [finding.to_dict() for finding in synthesis.findings]
    coverage_map, writer_trace = build_coverage_aware_writer_inputs(
        coverage_trace=trace.model_dump(mode="json"),
        synthesis_findings=findings,
        gap_repair_summary={"new_evidence_count": 1},
        evidence_rows=[
            {
                "id": 1,
                "title": "Adoption study",
                "source_url": "https://example.com/adoption",
                "search_provider_chain": ["tavily"],
                "evidence_quality": "high",
                "selected_for_writer": True,
                "chunk_text": "Concrete evidence about adoption workflows and measured outcomes.",
            }
        ],
    )
    rendered = render_coverage_aware_findings(
        synthesis_findings=findings,
        coverage_trace=trace.model_dump(mode="json"),
        gap_repair_summary={"new_evidence_count": 1},
        evidence_rows=[
            {
                "id": 1,
                "title": "Adoption study",
                "source_url": "https://example.com/adoption",
                "search_provider_chain": ["tavily"],
                "evidence_quality": "high",
                "selected_for_writer": True,
                "chunk_text": "Concrete evidence about adoption workflows and measured outcomes.",
            }
        ],
    )

    assert synthesis.trace["total_findings"] == 2
    assert coverage_map["sections"][1]["coverage_status"] == "weak"
    assert writer_trace["high_priority_gap_count"] == 1
    assert writer_trace["coverage_evidence_pack_count"] == 2
    assert writer_trace["top_evidence_snippet_count"] == 1
    assert writer_trace["insight_layer_enabled"] is False
    assert coverage_map["sections"][0]["top_evidence"][0]["evidence_id"] == "E1"
    assert "coverage_evidence_packs" in coverage_map
    assert "benchmark-grade deep research report" in rendered
    assert "Coverage Evidence Pack for COV_001" in rendered
    assert "Top Evidence Snippets for COV_001" in rendered
    assert "Concrete evidence about adoption workflows" in rendered
    assert "Do not let evidence-gap caution shrink covered sections" in rendered
    assert "comparison matrix" in rendered
    assert "Evidence Gap Note" in rendered
    assert "COV_002" in rendered


def test_synthesis_and_writer_inputs_include_contradictions():
    trace = CoverageTrace(
        plan_id="coverage_test",
        total_items=1,
        covered_items=0,
        weak_items=0,
        missing_items=0,
        contradicted_items=1,
        high_priority_gaps=["COV_001"],
        items=[
            CoverageTraceItem(
                coverage_id="COV_001",
                description="Resolve conflicting adoption evidence.",
                category="limitation_or_risk",
                priority="high",
                status="contradicted",
                assigned_task_ids=["T1"],
                evidence_ids=["E11", "E12"],
                source_families=["web"],
                evidence_quality="high",
                gap_reason="E11 conflicts with E12.",
                recommended_action="research_level_gap_retrieval",
            )
        ],
    )
    synthesis = build_synthesis_result(
        coverage_trace=trace,
        task_outputs={"T1": {"summary": "Adoption evidence conflicts."}},
        gap_repair_summary=None,
    )
    findings = [finding.to_dict() for finding in synthesis.findings]
    coverage_map, writer_trace = build_coverage_aware_writer_inputs(
        coverage_trace=trace.model_dump(mode="json"),
        synthesis_findings=findings,
        gap_repair_summary=None,
    )
    rendered = render_coverage_aware_findings(
        synthesis_findings=findings,
        coverage_trace=trace.model_dump(mode="json"),
        gap_repair_summary=None,
    )

    assert findings[0]["contradictions"] == ["E11 conflicts with E12."]
    assert coverage_map["sections"][0]["coverage_status"] == "contradicted"
    assert writer_trace["missing_or_weak_sections"][0]["coverage_status"] == "contradicted"
    assert "Contradictions: E11 conflicts with E12." in rendered


@pytest.mark.asyncio
async def test_dag_supervisor_writes_synthesis_and_writer_artifacts(tmp_path, monkeypatch):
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
        evidence_id = 1 if "COV_001" in task.coverage_ids else 2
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
                "retrieval_broker_trace": {
                    "task_id": task.task_id,
                    "task_type": task.task_type,
                    "coverage_ids": list(task.coverage_ids),
                    "preferred_source_families": ["memory", "web"],
                    "actual_source_families": ["web"],
                    "fallbacks": [
                        {
                            "source_family": "memory",
                            "reason": "retrieval_status=failed",
                        }
                    ],
                    "results_by_family": {"memory": 0, "web": 1},
                    "provider_by_family": {
                        "memory": "evidence_memory",
                        "web": "local_mock",
                    },
                    "retrieval_status": "success",
                },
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
                "enable_gap_repair": False,
                "enable_synthesis_engine": True,
                "enable_coverage_aware_writer": True,
                "enable_provider_reliability_policy": True,
                "enable_run_manifest": True,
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

    assert result["synthesis_findings"]
    assert result["insight_plan"]
    assert result["insight_cards"]
    assert result["insight_card_check_trace"]
    assert result["writer_argument_input"]
    assert result["final_report_coverage_map"]
    assert "[COVERAGE_AWARE_WRITER_INPUT_BEGIN]" in result["notes"][0]
    assert "[INSIGHT_ARGUMENT_INPUT_BEGIN]" in result["notes"][0]
    assert (tmp_path / "synthesis_findings.json").exists()
    assert (tmp_path / "synthesis_trace.json").exists()
    assert (tmp_path / "insight_plan.json").exists()
    assert (tmp_path / "insight_cards.json").exists()
    assert (tmp_path / "insight_card_check_trace.json").exists()
    assert (tmp_path / "writer_argument_input.json").exists()
    assert (tmp_path / "final_report_coverage_map.json").exists()
    assert (tmp_path / "writer_trace.json").exists()
    assert (tmp_path / "provider_health_trace.json").exists()
    assert (tmp_path / "provider_error_trace.json").exists()
    assert (tmp_path / "fallback_trace.json").exists()
    assert (tmp_path / "task_plan.json").exists()
    assert (tmp_path / "budget_trace.json").exists()
    assert (tmp_path / "run_manifest.json").exists()
    assert result["provider_health_trace"][0]["provider"] == "evidence_memory"
    assert result["fallback_trace"][0]["from_source_family"] == "memory"
    assert result["budget_trace"]["schema_version"] == "budget_trace_v1"
    assert result["evidence_canonicalization_trace"]
    assert result["evidence_canonicalization_trace"][0]["action"] in {
        "single_canonical_record",
        "merged_duplicate_group",
    }
    assert result["run_manifest"]["artifact_counts"]["present"] > 10
    artifacts = {
        artifact["name"]: artifact["status"]
        for artifact in result["run_manifest"]["artifacts"]
    }
    assert artifacts["task_plan.json"] == "present"
    assert artifacts["budget_trace.json"] == "present"
    assert artifacts["insight_plan.json"] == "present"
    assert artifacts["writer_argument_input.json"] == "present"


@pytest.mark.asyncio
async def test_final_report_generation_writes_writer_artifacts(tmp_path):
    model = DummyFinalModel()
    state = {
        "messages": [HumanMessage(content="请生成报告")],
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\n[COVERAGE_AWARE_WRITER_INPUT_BEGIN]\nCoverage\n[COVERAGE_AWARE_WRITER_INPUT_END]\n[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "raw_notes": ["raw note"],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG context here",
        "final_report_coverage_map": {
            "sections": [
                {
                    "section_title": "Claim-bound Evidence",
                    "coverage_ids": ["COV_001"],
                    "coverage_status": "covered",
                    "evidence_ids": ["E1"],
                    "top_evidence": [
                        {
                            "evidence_id": "E1",
                            "chunk_id": "DOC_CLAIM_C0000",
                            "support_status": "supported",
                            "supported_claims": ["The benchmark reports recall@10."],
                            "excerpt": "The benchmark reports recall@10.",
                        },
                        {
                            "evidence_id": "E2",
                            "chunk_id": "DOC_BAD_C0000",
                            "support_status": "unsupported",
                            "supported_claims": [
                                "This unsupported claim should not be writer-visible."
                            ],
                            "excerpt": "Unsupported claim.",
                        },
                    ],
                }
            ]
        },
        "writer_trace": {"coverage_aware": True},
        "synthesis_trace": {"total_findings": 1},
        "synthesis_findings": [{"finding_id": "FIND_001"}],
        "run_manifest": {"run_id": "old"},
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=model,
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(
            state,
            {
                "configurable": {
                    "final_report_model": "openai:gpt-4.1",
                    "final_report_model_max_tokens": 1000,
                    "dag_trace_dir": str(tmp_path),
                    "enable_run_manifest": True,
                    "enable_claim_evidence_outline": True,
                }
            },
        )

    assert result["final_report_coverage_map"] == state["final_report_coverage_map"]
    assert result["writer_trace"]["coverage_aware"] is True
    assert result["writer_trace"]["writer_model"] == "openai:gpt-4.1"
    assert "input_tokens" in result["writer_trace"]
    assert "output_tokens" in result["writer_trace"]
    assert result["writer_trace"]["fallback_used"] is False
    assert result["race_insight_preflight"]["metadata"]["schema_version"] == "race_insight_preflight_v1"
    assert result["writer_trace"]["insight_revision_used"] is False
    assert (tmp_path / "final_report_coverage_map.json").exists()
    assert (tmp_path / "writer_trace.json").exists()
    assert (tmp_path / "race_insight_preflight.json").exists()
    assert (tmp_path / "run_manifest.json").exists()
    assert result["run_manifest"]["run_id"] == "test_plan"
    prompt_text = model.messages[0].content
    assert "The benchmark reports recall@10." in prompt_text
    assert "[[cite:DOC_CLAIM_C0000]]" in prompt_text
    assert "This unsupported claim should not be writer-visible." not in prompt_text
    outline = json.loads((tmp_path / "claim_evidence_outline.json").read_text())
    assert outline["summary"]["keep_claim_count"] == 1
    assert outline["summary"]["repair_claim_count"] == 1


@pytest.mark.asyncio
async def test_final_report_generation_falls_back_to_original_writer(tmp_path):
    state = {
        "messages": [HumanMessage(content="请生成报告")],
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\n[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG context here",
        "writer_trace": {"coverage_aware": True},
    }

    class FailingPrimaryModel:
        async def ainvoke(self, messages):
            del messages
            raise RuntimeError("primary writer failed")

    class FallbackModel:
        async def ainvoke(self, messages):
            del messages
            return AIMessage(content="fallback report")

    def fake_build_chat_model(model_name, *args, **kwargs):
        del args, kwargs
        if model_name == "deepseek:deepseek-v4-flash":
            return FailingPrimaryModel()
        return FallbackModel()

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        side_effect=fake_build_chat_model,
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(
            state,
            {
                "configurable": {
                    "dag_trace_dir": str(tmp_path),
                    "enable_run_manifest": False,
                    "enable_pro_final_writer": True,
                    "final_report_model": "deepseek:deepseek-v4-flash",
                    "final_writer_fallback_model": "deepseek:deepseek-chat",
                    "final_report_max_tokens": 1000,
                }
            },
        )

    assert result["final_report"] == "fallback report"
    assert result["writer_trace"]["fallback_used"] is True
    assert result["writer_trace"]["error"] == "primary writer failed"


@pytest.mark.asyncio
async def test_final_report_generation_times_out_with_writer_trace(tmp_path):
    state = {
        "messages": [HumanMessage(content="请生成报告")],
        "notes": ["[DAG_AGGREGATED_CONTEXT_BEGIN]\n[DAG_AGGREGATED_CONTEXT_END]"],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG context here",
        "writer_trace": {"coverage_aware": True},
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=SlowFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(
            state,
            {
                "configurable": {
                    "dag_trace_dir": str(tmp_path),
                    "enable_run_manifest": False,
                    "final_report_model": "openai:gpt-4.1",
                    "final_report_timeout_seconds": 0.01,
                    "final_report_max_tokens": 1000,
                }
            },
        )

    writer_trace = json.loads((tmp_path / "writer_trace.json").read_text())

    assert "timed out" in result["final_report"]
    assert "timed out" in writer_trace["error"]
    assert writer_trace["timeout_seconds"] == 0.01
    assert writer_trace["status"] == "started"
    assert writer_trace["input_chars"] > 0


@pytest.mark.asyncio
async def test_final_report_generation_can_run_one_shot_insight_revision(tmp_path):
    state = {
        "messages": [HumanMessage(content="Please compare A2A and MCP")],
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\n"
            "[INSIGHT_ARGUMENT_INPUT_BEGIN]\nInsight\n[INSIGHT_ARGUMENT_INPUT_END]\n"
            "[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": {"T1": {"summary": "test"}},
        "dag_execution_summary": {"total_tasks": 1},
        "dag_final_context": "DAG context here",
        "writer_trace": {"coverage_aware": True},
        "writer_argument_input": {
            "task_archetype": "protocol_comparison",
            "insight_cards": [],
        },
    }

    class SequentialFinalModel:
        def __init__(self):
            self.calls = 0

        async def ainvoke(self, messages):
            del messages
            self.calls += 1
            if self.calls == 1:
                return AIMessage(content="A2A has features. MCP has tools.")
            return AIMessage(
                content=(
                    "## Mechanism-level Comparison\n"
                    "## Innovation Assessment\n"
                    "## Problem-Solution Map\n"
                    "## Trade-offs and Failure Modes\n"
                    "## Strategic Implications\n"
                    "Revised insight report."
                )
            )

    model = SequentialFinalModel()

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=model,
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(
            state,
            {
                "configurable": {
                    "final_report_model": "openai:gpt-4.1",
                    "final_report_model_max_tokens": 1000,
                    "dag_trace_dir": str(tmp_path),
                    "enable_run_manifest": False,
                    "red_blue_enabled": False,
                    "enable_insight_preflight": True,
                    "enable_insight_one_shot_revision": True,
                }
            },
        )

    assert "Revised insight report" in result["final_report"]
    assert result["writer_trace"]["insight_revision_used"] is True
    assert result["writer_trace"]["insight_revision_rounds"] == 1
    assert result["writer_revision_trace"]["revision_rounds"] == 1
    assert (tmp_path / "writer_revision_trace.json").exists()
