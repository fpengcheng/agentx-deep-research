import json
from pathlib import Path
from unittest.mock import patch

import pytest

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict


def _build_full_config(tmp_path: Path, **overrides) -> dict:
    configurable = {
        "final_report_model": "openai:gpt-4.1",
        "final_report_model_max_tokens": 1000,
        "embedding_provider": "mock",
        "embedding_model": "text-embedding-v4",
        "embedding_fallback_provider": "mock",
        "evidence_db_path": str(tmp_path / "evidence.db"),
        "search_provider_chain": ["local_mock"],
        "red_blue_enabled": True,
        "red_blue_mode": "full",
        "red_blue_max_claims": 20,
        "red_blue_max_claims_to_verify": 6,
        "red_blue_max_claims_to_revise": 3,
        "red_blue_verify_only_risky_claims": True,
        "red_blue_max_active_search_claims": 3,
        "red_blue_active_search_top_k": 3,
        "red_blue_active_search_timeout": 30,
        "red_blue_active_search_write_back": True,
        "red_blue_active_search_source_stage": "red_blue_active_search",
        "red_blue_enable_iterative_retrieval": False,
        "red_blue_max_full_claims": 1,
        "red_blue_max_retrieval_rounds": 3,
        "red_blue_min_confidence_to_stop": 0.8,
        "red_blue_max_total_llm_calls": 30,
        "red_blue_timeout_seconds": 120,
    }
    configurable.update(overrides)
    return {"configurable": configurable}


class _SupportedStructuredModel:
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
            reason="Iterative retrieval found enough support.",
            suggested_action="VERIFY",
            confidence=0.84,
        )


class _WeakStructuredModel:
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
            verdict="weakly_supported",
            issue_type="partial_support",
            severity="medium",
            reason="Search found related evidence, but confidence stays low.",
            suggested_action="ADD_CITATION",
            confidence=0.55,
        )


@pytest.mark.asyncio
async def test_full_mode_writes_iterative_trace_and_stops_on_confidence(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_full_config(tmp_path, enable_claim_level_gap_repair=True)

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_SupportedStructuredModel(),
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

    trace_path = Path(result.artifact_dir, "iterative_retrieval_trace.json")
    assert trace_path.exists()
    trace = json.loads(trace_path.read_text(encoding="utf-8"))

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["iterative_retrieval_enabled"] is True
    assert result.audit["summary"]["iterative_retrieval_rounds"] == 1
    assert result.audit["summary"]["iterative_retrieval_stop_reason"] == "confidence_threshold_met"
    assert result.audit["summary"]["claim_level_gap_repair_enabled"] is True
    assert result.audit["summary"]["claim_level_gap_repair_attempt_count"] == 1
    assert result.audit["summary"]["claim_level_gap_repair_success_count"] == 1
    assert trace["enabled"] is True
    assert trace["total_rounds"] == 1
    assert trace["stop_reason"] == "confidence_threshold_met"
    assert trace["rounds"][0]["claim_records"][0]["verdict_before_search"] == "unsupported"
    assert trace["rounds"][0]["claim_records"][0]["verdict_after_search"] == "supported"
    assert trace["rounds"][0]["claim_records"][0]["source_stage"] == "claim_level_gap_repair"
    assert trace["rounds"][0]["claim_records"][0]["repair_reason"] == "unsupported_high"
    assert result.audit["claim_audits"][0]["iterative_retrieval_events"]

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    claim_rows = store.list_claim_active_search_evidence(
        claim_id="C1",
        source_stage="claim_level_gap_repair",
    )
    assert claim_rows


@pytest.mark.asyncio
async def test_full_mode_respects_max_rounds_when_confidence_stays_low(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_full_config(
        tmp_path,
        red_blue_max_retrieval_rounds=2,
        red_blue_min_confidence_to_stop=0.95,
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_WeakStructuredModel(),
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

    trace = json.loads(
        Path(result.artifact_dir, "iterative_retrieval_trace.json").read_text(
            encoding="utf-8"
        )
    )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["iterative_retrieval_rounds"] == 2
    assert result.audit["summary"]["iterative_retrieval_stop_reason"] == "max_rounds_reached"
    assert trace["total_rounds"] == 2
    assert trace["stop_reason"] == "max_rounds_reached"
    assert len(result.audit["claim_audits"][0]["iterative_retrieval_events"]) == 2


@pytest.mark.asyncio
async def test_full_mode_respects_v3_iterative_round_guard(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."
    config = _build_full_config(
        tmp_path,
        red_blue_max_retrieval_rounds=3,
        max_iterative_retrieval_rounds=1,
        red_blue_min_confidence_to_stop=0.95,
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_WeakStructuredModel(),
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

    trace = json.loads(
        Path(result.artifact_dir, "iterative_retrieval_trace.json").read_text(
            encoding="utf-8"
        )
    )

    assert result.audit["status"] == "success"
    assert result.audit["summary"]["iterative_retrieval_rounds"] == 1
    assert trace["total_rounds"] == 1
    assert trace["stop_reason"] == "max_rounds_reached"
