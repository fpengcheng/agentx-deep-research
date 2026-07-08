from pathlib import Path
from unittest.mock import patch

import pytest

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict


def _build_config(tmp_path: Path, **overrides) -> dict:
    configurable = {
        "final_report_model": "openai:gpt-4.1",
        "final_report_model_max_tokens": 1000,
        "embedding_provider": "mock",
        "embedding_model": "text-embedding-v4",
        "embedding_fallback_provider": "mock",
        "evidence_db_path": str(tmp_path / "evidence.db"),
        "red_blue_enabled": True,
        "red_blue_mode": "lite",
        "red_blue_max_claims": 20,
        "red_blue_max_claims_to_verify": 6,
        "red_blue_max_claims_to_revise": 3,
        "red_blue_verify_only_risky_claims": True,
    }
    configurable.update(overrides)
    return {"configurable": configurable}


class _FakeStructuredModel:
    def __init__(self) -> None:
        self.calls = 0

    def with_structured_output(self, *_args, **_kwargs):
        return self

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        self.calls += 1
        prompt = "\n".join(str(message.content) for message in messages)
        claim_id = "C1"
        for line in prompt.splitlines():
            if line.startswith("Claim ID: "):
                claim_id = line.split(": ", 1)[1].strip()
                break
        return RedVerdict(
            claim_id=claim_id,
            verdict="weakly_supported",
            issue_type="overclaim",
            severity="medium",
            reason="This claim overstates what the cited evidence can support.",
            suggested_action="MODIFY",
            confidence=0.71,
        )


@pytest.mark.asyncio
async def test_citation_marker_binding_path(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    first_id = store.add_evidence(
        task_id="T1",
        query="a2a",
        source_url="https://example.com/a2a",
        title="A2A",
        chunk_text="A2A enables agent-to-agent interoperability across systems.",
        summary="A2A interoperability",
        search_provider_chain=["tavily"],
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="writer selected",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=True,
        relevance_score=0.8,
        mmr_score=0.7,
        embedding_path=None,
        score=0.9,
    )
    report = f"A2A is a directly cited verifier evidence row.[E{first_id}]"

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=_build_config(tmp_path),
    )

    bindings = Path(result.artifact_dir, "claim_evidence_bindings.json").read_text()
    assert result.audit["status"] == "success"
    assert result.audit["summary"]["claims_with_citation"] > 0
    assert '"binding_method": "citation_marker"' in bindings
    assert result.after_report == report


@pytest.mark.asyncio
async def test_risky_claim_triggers_red_review_and_modify(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    first_id = store.add_evidence(
        task_id="T1",
        query="verifier",
        source_url="https://example.com/verifier",
        title="Verifier evidence",
        chunk_text="The verifier improves citation grounding in some cases but does not guarantee perfection.",
        summary="Verifier limitations",
        search_provider_chain=["tavily"],
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="writer selected",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=True,
        relevance_score=0.9,
        mmr_score=0.8,
        embedding_path=None,
        score=0.9,
    )
    fake_model = _FakeStructuredModel()
    report = (
        "This cited source proves the verifier always achieves perfect citation accuracy "
        f"across every report.[E{first_id}]"
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=fake_model,
    ), patch(
        "open_deep_research.verifier.red_agent.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await run_red_blue_verifier(
            report=report,
            evidence_db_path=str(tmp_path / "evidence.db"),
            final_report_input_findings=None,
            config=_build_config(tmp_path),
        )

    rule_flags = Path(result.artifact_dir, "rule_flags.json").read_text()
    verdicts = Path(result.artifact_dir, "red_verdicts.json").read_text()
    actions = Path(result.artifact_dir, "revision_actions.json").read_text()
    assert result.audit["status"] == "success"
    assert fake_model.calls == 1
    assert "overclaim_risk" in rule_flags
    assert '"verdict": "weakly_supported"' in verdicts
    assert '"action": "MODIFY"' in actions
    assert result.after_report != report
    assert "NEEDS_HUMAN_REVIEW" not in result.after_report


@pytest.mark.asyncio
async def test_no_evidence_path_produces_non_verify_action(tmp_path: Path):
    report = "This module always eliminates every factual error in every report."

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "empty.db"),
        final_report_input_findings=None,
        config=_build_config(tmp_path),
    )

    rule_flags = Path(result.artifact_dir, "rule_flags.json").read_text()
    verdicts = Path(result.artifact_dir, "red_verdicts.json").read_text()
    actions = Path(result.artifact_dir, "revision_actions.json").read_text()
    assert result.audit["status"] == "success"
    assert "no_evidence" in rule_flags
    assert '"verdict": "unsupported"' in verdicts
    assert any(action in actions for action in ('"action": "DELETE"', '"action": "NEEDS_HUMAN_REVIEW"'))


@pytest.mark.asyncio
async def test_failure_writes_minimal_audit_fields(tmp_path: Path):
    invalid_db = tmp_path / "invalid_db"
    invalid_db.mkdir()

    result = await run_red_blue_verifier(
        report="A verifier failure should still emit a minimal audit.",
        evidence_db_path=str(invalid_db),
        final_report_input_findings=None,
        config=_build_config(tmp_path),
    )

    assert result.after_report == result.before_report
    assert result.audit["status"] == "failed"
    assert result.audit["error"]
    assert result.audit["pipeline_version"]
    assert result.audit["schema_version"]
    assert result.audit["config_snapshot"]
    assert Path(result.audit["before_report_path"]).exists()
