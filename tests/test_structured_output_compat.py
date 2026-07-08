import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.types import Command

from open_deep_research.dag.planner import generate_dag_plan
from open_deep_research.deep_researcher import clarify_with_user, write_research_brief
from open_deep_research.state import ClarifyWithUser, ResearchQuestion
from open_deep_research.utils import prepare_structured_output_messages, summarize_webpage
from open_deep_research.verifier.red_agent import (
    normalize_red_verdict_payload,
    review_claims_with_red_agent,
)
from open_deep_research.verifier.schemas import (
    AtomicClaim,
    BoundEvidence,
    ClaimEvidenceBinding,
    RuleScanResult,
)


class _StructuredResponse:
    def __init__(self, payload):
        self.payload = payload
        self.messages = None

    def with_structured_output(self, *_args, **_kwargs):
        return self

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        self.messages = messages
        return self.payload


class _SummaryPayload:
    def __init__(self, summary: str, key_excerpts: str):
        self.summary = summary
        self.key_excerpts = key_excerpts


class _RawJsonResponse:
    def __init__(self, content: str):
        self.content = content
        self.messages = None

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        self.messages = messages
        return AIMessage(content=self.content)


def test_prepare_structured_output_messages_injects_json_for_deepseek():
    messages = [HumanMessage(content="Summarize this content.")]

    prepared = prepare_structured_output_messages(
        "deepseek:deepseek-v4-flash",
        messages,
    )

    assert "json" in prepared[0].content.lower()
    assert "Summarize this content." in prepared[0].content


def test_prepare_structured_output_messages_leaves_openai_untouched():
    messages = [HumanMessage(content="Summarize this content.")]

    prepared = prepare_structured_output_messages("openai:gpt-4.1", messages)

    assert prepared[0].content == "Summarize this content."


def test_prepare_structured_output_messages_prepends_when_no_human_message():
    messages = [SystemMessage(content="Schema comes from the runtime.")]

    prepared = prepare_structured_output_messages(
        "deepseek:deepseek-v4-flash",
        messages,
    )

    assert isinstance(prepared[0], HumanMessage)
    assert "json" in prepared[0].content.lower()
    assert prepared[1].content == "Schema comes from the runtime."


def test_normalize_red_verdict_payload_maps_near_miss_fields():
    verdict = normalize_red_verdict_payload(
        {
            "claimId": "C6",
            "verdict": "unsupported",
            "reasoning": "The evidence is too weak to support the claim.",
            "ruleFlags": ["overclaim_risk"],
        },
        claim_id="C6",
    )

    assert verdict.claim_id == "C6"
    assert verdict.verdict == "unsupported"
    assert verdict.issue_type == "overclaim"
    assert verdict.severity == "medium"
    assert verdict.reason == "The evidence is too weak to support the claim."
    assert verdict.suggested_action == "NEEDS_HUMAN_REVIEW"
    assert verdict.confidence == pytest.approx(0.8)


def test_normalize_red_verdict_payload_rejects_missing_verdict():
    with pytest.raises(ValueError, match="verdict missing"):
        normalize_red_verdict_payload(
            {
                "claimId": "C6",
                "reasoning": "The output is incomplete.",
            },
            claim_id="C6",
        )


@pytest.mark.asyncio
async def test_summarize_webpage_injects_json_for_deepseek():
    model = _StructuredResponse(_SummaryPayload("Short summary", "Key excerpt"))

    result = await summarize_webpage(
        model,
        "A long webpage body",
        model_name="deepseek:deepseek-v4-flash",
    )

    assert "Short summary" in result
    assert "json" in model.messages[0].content.lower()


@pytest.mark.asyncio
async def test_clarify_with_user_injects_json_for_deepseek(monkeypatch):
    model = _StructuredResponse(
        ClarifyWithUser(
            need_clarification=False,
            question="",
            verification="Proceeding to research.",
        )
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher.build_chat_model",
        lambda *_args, **_kwargs: model,
    )

    result = await clarify_with_user(
        state={"messages": [HumanMessage(content="Research AI agents.")]},
        config={
            "configurable": {
                "allow_clarification": True,
                "research_model": "deepseek:deepseek-v4-flash",
                "research_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
            }
        },
    )

    assert isinstance(result, Command)
    assert "json" in model.messages[0].content.lower()


@pytest.mark.asyncio
async def test_write_research_brief_injects_json_for_deepseek(monkeypatch):
    model = _StructuredResponse(
        ResearchQuestion(
            research_brief="Research the adoption of AI coding agents in engineering teams."
        )
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher.build_chat_model",
        lambda *_args, **_kwargs: model,
    )

    result = await write_research_brief(
        state={"messages": [HumanMessage(content="Research AI agents.")]},
        config={
            "configurable": {
                "research_model": "deepseek:deepseek-v4-flash",
                "research_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
                "max_concurrent_research_units": 3,
                "max_researcher_iterations": 2,
            }
        },
    )

    assert isinstance(result, Command)
    assert "json" in model.messages[0].content.lower()


@pytest.mark.asyncio
async def test_generate_dag_plan_injects_json_for_deepseek(monkeypatch):
    from open_deep_research.dag.task_schema import DAGPlan, DAGTaskPlan, TaskExpectedOutput

    model = _StructuredResponse(
        DAGPlan(
            plan_id="P1",
            user_goal="Research AI coding agents.",
            planning_rationale="Use one synthesis task.",
            tasks=[
                DAGTaskPlan(
                    task_id="T1",
                    title="Collect evidence",
                    task_type="research",
                    objective="Find sources.",
                    query="AI coding agents 2025",
                    dependencies=[],
                    dependency_reason="Root task",
                    expected_output=TaskExpectedOutput(summary="Sources"),
                )
            ],
        )
    )
    monkeypatch.setattr(
        "open_deep_research.dag.planner.build_chat_model",
        lambda *_args, **_kwargs: model,
    )

    await generate_dag_plan(
        research_brief="Research AI coding agents.",
        configurable=type(
            "Cfg",
            (),
            {
                "research_model": "deepseek:deepseek-v4-flash",
                "research_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
                "max_dag_tasks": 8,
            },
        )(),
        config={"configurable": {}},
    )

    assert "json" in model.messages[0].content.lower()


@pytest.mark.asyncio
async def test_red_agent_injects_json_for_deepseek(monkeypatch):
    model = _RawJsonResponse(
        '{"claimId":"C1","verdict":"unsupported","reasoning":"The evidence is too weak to support the claim.","ruleFlags":["overclaim_risk"]}'
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.red_agent.build_chat_model",
        lambda *_args, **_kwargs: model,
    )

    await review_claims_with_red_agent(
        claims=[
            AtomicClaim(
                claim_id="C1",
                claim_text="A2A is designed for agent-to-agent interoperability.",
                section="Summary",
            )
        ],
        bindings=[
            ClaimEvidenceBinding(
                claim_id="C1",
                claim_text="A2A is designed for agent-to-agent interoperability.",
                binding_method="citation_marker",
                bound_evidence=[
                    BoundEvidence(
                        evidence_id="E1",
                        chunk_text="A2A enables agent interoperability.",
                        evidence_quality="high",
                        source_url="https://example.com",
                    )
                ],
            )
        ],
        rule_results=[
            RuleScanResult(
                claim_id="C1",
                flags=["overclaim_risk"],
                risk_score=0.4,
                need_llm_review=True,
            )
        ],
        config={
            "configurable": {
                "final_report_model": "deepseek:deepseek-v4-flash",
                "final_report_model_max_tokens": 1000,
                "max_structured_output_retries": 1,
                "red_blue_verify_only_risky_claims": True,
                "red_blue_max_claims_to_verify": 6,
            }
        },
    )

    assert "json" in model.messages[0].content.lower()
    assert "claim_id, verdict, issue_type, severity, reason, suggested_action, confidence" in model.messages[0].content
    assert "Example JSON" in model.messages[0].content
