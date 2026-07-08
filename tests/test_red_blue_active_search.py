from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier.active_search import (
    run_active_search_for_claims,
    select_active_search_candidates,
)
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import (
    ActiveSearchResult,
    AtomicClaim,
    BoundEvidence,
    ClaimEvidenceBinding,
    RedVerdict,
    RuleScanResult,
)


def _build_standard_config(tmp_path: Path, **overrides) -> dict:
    configurable = {
        "final_report_model": "openai:gpt-4.1",
        "final_report_model_max_tokens": 1000,
        "embedding_provider": "mock",
        "embedding_model": "text-embedding-v4",
        "embedding_fallback_provider": "mock",
        "evidence_db_path": str(tmp_path / "evidence.db"),
        "search_provider_chain": ["local_mock"],
        "red_blue_enabled": True,
        "red_blue_mode": "standard",
        "red_blue_max_claims": 20,
        "red_blue_max_claims_to_verify": 6,
        "red_blue_max_claims_to_revise": 3,
        "red_blue_verify_only_risky_claims": True,
        "red_blue_max_active_search_claims": 3,
        "red_blue_active_search_top_k": 3,
        "red_blue_active_search_timeout": 30,
        "red_blue_active_search_write_back": True,
        "red_blue_active_search_source_stage": "red_blue_active_search",
    }
    configurable.update(overrides)
    return {"configurable": configurable}


class _FakeStructuredModel:
    def with_structured_output(self, *_args, **_kwargs):
        return self

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        claim_id = "C1"
        for message in messages:
            for line in str(message.content).splitlines():
                if line.startswith("Claim ID: "):
                    claim_id = line.split(": ", 1)[1].strip()
                    break
        return RedVerdict(
            claim_id=claim_id,
            verdict="supported",
            issue_type="resolved_with_search",
            severity="low",
            reason="Active search found enough support for this claim.",
            suggested_action="VERIFY",
            confidence=0.83,
        )


class _FakeDeepSeekJsonModel:
    def __init__(self):
        self.calls = 0

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        del messages
        self.calls += 1
        return AIMessage(
            content=(
                '{"claim_id":"C1","verdict":"supported","issue_type":"none",'
                '"severity":"none","reason":"Active search found enough support '
                'for this claim.","suggested_action":"VERIFY","confidence":0.84}'
            )
        )


def test_supported_claim_does_not_trigger_active_search():
    claims = [AtomicClaim(claim_id="C1", claim_text="A supported claim.")]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="A supported claim.",
            bound_evidence=[],
            binding_method="none",
        )
    ]
    rules = [RuleScanResult(claim_id="C1", flags=[], risk_score=0.0, need_llm_review=False)]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="Already supported.",
            suggested_action="VERIFY",
            confidence=0.9,
        )
    ]

    candidates = select_active_search_candidates(
        claims=claims,
        bindings=bindings,
        rule_flags=rules,
        red_verdicts=verdicts,
        max_active_search_claims=3,
    )

    assert candidates == []


def test_v3_repair_verdicts_trigger_active_search():
    claims = [
        AtomicClaim(claim_id="C1", claim_text="Claim needs context."),
        AtomicClaim(claim_id="C2", claim_text="Claim violates source constraints."),
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text=claims[0].claim_text,
            bound_evidence=[],
            binding_method="none",
        ),
        ClaimEvidenceBinding(
            claim_id="C2",
            claim_text=claims[1].claim_text,
            bound_evidence=[
                BoundEvidence(
                    evidence_id="E1",
                    chunk_text="Non-compliant evidence.",
                    evidence_quality="source_constraint_violation",
                )
            ],
            binding_method="legacy",
        ),
    ]
    rules = [
        RuleScanResult(
            claim_id="C1",
            flags=["needs_more_context"],
            risk_score=1.0,
            need_llm_review=True,
        ),
        RuleScanResult(
            claim_id="C2",
            flags=["source_constraint_violation"],
            risk_score=1.0,
            need_llm_review=True,
        ),
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="needs_more_context",
            issue_type="needs_more_context",
            severity="high",
            reason="Need more context.",
            suggested_action="NEEDS_HUMAN_REVIEW",
            confidence=0.8,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="source_constraint_violation",
            issue_type="source_constraint_violation",
            severity="high",
            reason="Wrong source type.",
            suggested_action="NEEDS_HUMAN_REVIEW",
            confidence=0.8,
        ),
    ]

    candidates = select_active_search_candidates(
        claims=claims,
        bindings=bindings,
        rule_flags=rules,
        red_verdicts=verdicts,
        max_active_search_claims=5,
    )

    assert [candidate.reason for candidate in candidates] == [
        "needs_more_context",
        "source_constraint_violation",
    ]


@pytest.mark.asyncio
async def test_active_search_respects_claim_repair_budget(tmp_path: Path):
    claims = [
        AtomicClaim(claim_id=f"C{index}", claim_text=f"Unsupported claim {index}.")
        for index in range(1, 4)
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            bound_evidence=[],
            binding_method="none",
        )
        for claim in claims
    ]
    rules = [
        RuleScanResult(
            claim_id=claim.claim_id,
            flags=["no_evidence"],
            risk_score=1.0,
            need_llm_review=True,
        )
        for claim in claims
    ]
    verdicts = [
        RedVerdict(
            claim_id=claim.claim_id,
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="No evidence.",
            suggested_action="NEEDS_HUMAN_REVIEW",
            confidence=0.95,
        )
        for claim in claims
    ]
    config = _build_standard_config(
        tmp_path,
        red_blue_max_active_search_claims=3,
        max_claims_to_repair=1,
        max_total_active_search=12,
    )

    result = await run_active_search_for_claims(
        claims=claims,
        bindings=bindings,
        rule_flags=rules,
        red_verdicts=verdicts,
        evidence_db_path=str(tmp_path / "evidence.db"),
        config=config,
        active_search_run_id="run_budget",
    )

    assert result.searched_claims == 1
    assert result.total_candidate_claims == 1
    assert result.budget["claim_budget_for_call"] == 1


@pytest.mark.asyncio
async def test_active_search_stops_when_total_budget_exhausted(tmp_path: Path):
    claim = AtomicClaim(claim_id="C1", claim_text="Unsupported claim.")
    binding = ClaimEvidenceBinding(
        claim_id="C1",
        claim_text=claim.claim_text,
        bound_evidence=[],
        binding_method="none",
    )
    rule = RuleScanResult(
        claim_id="C1",
        flags=["no_evidence"],
        risk_score=1.0,
        need_llm_review=True,
    )
    verdict = RedVerdict(
        claim_id="C1",
        verdict="unsupported",
        issue_type="no_evidence",
        severity="high",
        reason="No evidence.",
        suggested_action="NEEDS_HUMAN_REVIEW",
        confidence=0.95,
    )
    config = _build_standard_config(tmp_path, max_total_active_search=1)

    result = await run_active_search_for_claims(
        claims=[claim],
        bindings=[binding],
        rule_flags=[rule],
        red_verdicts=[verdict],
        evidence_db_path=str(tmp_path / "evidence.db"),
        config=config,
        active_search_run_id="run_budget_exhausted",
        searches_used=1,
    )

    assert result.searched_claims == 0
    assert result.budget["stop_reason"] == "active_search_budget_exhausted"


@pytest.mark.asyncio
async def test_active_search_writes_back_metadata(tmp_path: Path):
    claims = [AtomicClaim(claim_id="C1", claim_text="This claim needs external support.")]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="This claim needs external support.",
            bound_evidence=[],
            binding_method="none",
        )
    ]
    rules = [
        RuleScanResult(
            claim_id="C1",
            flags=["no_evidence"],
            risk_score=1.0,
            need_llm_review=True,
        )
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="No evidence is bound yet.",
            suggested_action="NEEDS_HUMAN_REVIEW",
            confidence=0.95,
        )
    ]
    config = _build_standard_config(tmp_path)

    result = await run_active_search_for_claims(
        claims=claims,
        bindings=bindings,
        rule_flags=rules,
        red_verdicts=verdicts,
        evidence_db_path=str(tmp_path / "evidence.db"),
        config=config,
        active_search_run_id="run_test_standard",
    )

    assert isinstance(result, ActiveSearchResult)
    assert result.enabled is True
    assert result.searched_claims == 1
    assert result.records[0].new_evidence_ids

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    claim_rows = store.list_claim_active_search_evidence(claim_id="C1")
    assert claim_rows
    assert claim_rows[0]["metadata"]["source_stage"] == "red_blue_active_search"
    assert claim_rows[0]["metadata"]["claim_id"] == "C1"
    assert claim_rows[0]["metadata"]["fact_check_query"]
    assert claim_rows[0]["metadata"]["active_search_run_id"] == "run_test_standard"


@pytest.mark.asyncio
async def test_active_search_fulltext_write_back_creates_chunk_trace(tmp_path: Path):
    claims = [AtomicClaim(claim_id="C1", claim_text="This claim needs external support.")]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="This claim needs external support.",
            bound_evidence=[],
            binding_method="none",
        )
    ]
    rules = [
        RuleScanResult(
            claim_id="C1",
            flags=["no_evidence"],
            risk_score=1.0,
            need_llm_review=True,
        )
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="No evidence is bound yet.",
            suggested_action="NEEDS_HUMAN_REVIEW",
            confidence=0.95,
        )
    ]
    config = _build_standard_config(
        tmp_path,
        enable_claim_level_gap_repair=True,
        enable_fulltext_ingestion=True,
        enable_chunk_level_evidence=True,
        max_documents_to_fetch_per_task=2,
        max_chunks_per_document=2,
        max_chunks_for_task_writer=4,
    )

    result = await run_active_search_for_claims(
        claims=claims,
        bindings=bindings,
        rule_flags=rules,
        red_verdicts=verdicts,
        evidence_db_path=str(tmp_path / "evidence.db"),
        config=config,
        active_search_run_id="run_test_fulltext_active",
    )

    assert result.records[0].new_evidence_ids
    assert result.records[0].repair_reason == "unsupported_high"
    assert result.records[0].source_stage == "claim_level_gap_repair"

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    claim_rows = store.list_claim_active_search_evidence(
        claim_id="C1",
        source_stage="claim_level_gap_repair",
    )
    assert claim_rows
    chunk_id = claim_rows[0]["metadata"]["chunk_id"]
    assert claim_rows[0]["metadata"]["fulltext_ingestion"] is True
    assert claim_rows[0]["metadata"]["source_stage"] == "claim_level_gap_repair"
    assert claim_rows[0]["metadata"]["claim_level_gap_repair"] is True
    assert store.get_chunk(chunk_id) is not None

    trace = store.export_rag_trace("run_test_fulltext_active")
    assert trace["counts"]["documents"] > 0
    assert trace["counts"]["chunks"] > 0
    assert trace["counts"]["retrieval_events"] == 1
    assert trace["counts"]["chunk_scores"] > 0
    assert trace["retrieval_events"][0]["metadata"]["claim_id"] == "C1"
    assert trace["retrieval_events"][0]["metadata"]["source_stage"] == "claim_level_gap_repair"
    assert trace["retrieval_events"][0]["metadata"]["claim_level_gap_repair"] is True
    query_constraint_trace = trace["retrieval_events"][0]["metadata"][
        "query_constraint_trace"
    ]
    assert query_constraint_trace["constraints"]["claim_id"] == "C1"
    assert query_constraint_trace["constraints"]["source_stage"] == "claim_level_gap_repair"
    assert query_constraint_trace["source_policy"] == "claim_level_gap_repair"
    assert query_constraint_trace["provider_routing"]["active_search_result_count"] > 0


@pytest.mark.asyncio
async def test_standard_pipeline_rebinds_and_updates_verdict(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_standard_config(tmp_path)

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_FakeStructuredModel(),
    ), patch(
        "open_deep_research.verifier.red_agent.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await run_red_blue_verifier(
            report=report,
            evidence_db_path=str(tmp_path / "evidence.db"),
            final_report_input_findings=None,
            config=config,
        )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["active_search_enabled"] is True
    assert result.audit["summary"]["active_search_count"] == 1
    assert result.audit["summary"]["active_search_success_count"] == 1
    assert Path(result.artifact_dir, "active_search_trace.json").exists()
    assert result.audit["claim_audits"][0]["verdict_before_search"]["verdict"] == "unsupported"
    assert result.audit["claim_audits"][0]["verdict_after_search"]["verdict"] == "supported"
    assert result.audit["claim_audits"][0]["action_before_search"]["action"] in {
        "DELETE",
        "NEEDS_HUMAN_REVIEW",
    }
    assert result.audit["claim_audits"][0]["action_after_search"]["action"] == "VERIFY"

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    claim_rows = store.list_claim_active_search_evidence(claim_id="C1")
    assert claim_rows


@pytest.mark.asyncio
async def test_standard_pipeline_claim_level_gap_repair_stage_rebinds(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_standard_config(
        tmp_path,
        enable_claim_level_gap_repair=True,
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_FakeStructuredModel(),
    ), patch(
        "open_deep_research.verifier.red_agent.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await run_red_blue_verifier(
            report=report,
            evidence_db_path=str(tmp_path / "evidence.db"),
            final_report_input_findings=None,
            config=config,
        )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["claim_level_gap_repair_enabled"] is True
    assert result.audit["summary"]["claim_level_gap_repair_attempt_count"] == 1
    assert result.audit["summary"]["claim_level_gap_repair_success_count"] == 1
    assert result.audit["claim_audits"][0]["active_search_source_stage"] == "claim_level_gap_repair"
    assert result.audit["claim_audits"][0]["active_search_repair_reason"] == "unsupported_high"
    assert result.audit["claim_audits"][0]["verdict_after_search"]["verdict"] == "supported"

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    assert store.list_claim_active_search_evidence(
        claim_id="C1",
        source_stage="claim_level_gap_repair",
    )


@pytest.mark.asyncio
async def test_standard_pipeline_active_search_failure_keeps_before_verdict(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_standard_config(tmp_path, search_provider_chain=["missing_provider"])

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=config,
    )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["active_search_enabled"] is True
    assert result.audit["summary"]["active_search_count"] == 1
    assert result.audit["summary"]["active_search_error_count"] == 1
    assert result.audit["claim_audits"][0]["verdict_before_search"]["verdict"] == "unsupported"
    assert result.audit["claim_audits"][0]["verdict_after_search"]["verdict"] == "unsupported"


@pytest.mark.asyncio
async def test_standard_pipeline_deepseek_json_normalization_allows_active_search(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_standard_config(
        tmp_path,
        final_report_model="deepseek:deepseek-v4-flash",
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_FakeDeepSeekJsonModel(),
    ), patch(
        "open_deep_research.verifier.red_agent.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await run_red_blue_verifier(
            report=report,
            evidence_db_path=str(tmp_path / "evidence.db"),
            final_report_input_findings=None,
            config=config,
        )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["total_claims"] == 1
    assert result.audit["summary"]["active_search_enabled"] is True
    assert result.audit["summary"]["active_search_count"] == 1
    assert result.audit["summary"]["active_search_success_count"] == 1
    assert result.audit["claim_audits"][0]["verdict_before_search"]["verdict"] == "unsupported"
    assert result.audit["claim_audits"][0]["verdict_after_search"]["verdict"] == "supported"
