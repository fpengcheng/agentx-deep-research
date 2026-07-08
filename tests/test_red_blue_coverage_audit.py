from pathlib import Path

import pytest

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier.audit_writer import build_red_blue_audit
from open_deep_research.verifier.coverage_audit import (
    build_coverage_verdicts,
    build_section_unsupported_density,
)
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import AtomicClaim, RedVerdict


def build_coverage_trace() -> dict:
    return {
        "items": [
            {
                "coverage_id": "COV_001",
                "status": "covered",
                "evidence_ids": ["E1"],
            },
            {
                "coverage_id": "COV_002",
                "status": "weak",
                "evidence_ids": ["E2"],
            },
        ],
        "high_priority_gaps": ["COV_002"],
    }


def build_coverage_map() -> dict:
    return {
        "sections": [
            {
                "section_title": "Findings",
                "coverage_ids": ["COV_001"],
                "evidence_ids": ["E1"],
                "coverage_status": "covered",
                "limitations": [],
            },
            {
                "section_title": "Risks",
                "coverage_ids": ["COV_002"],
                "evidence_ids": ["E2"],
                "coverage_status": "weak",
                "limitations": ["Only one source family available."],
            },
        ]
    }


def test_coverage_audit_helpers_compute_section_and_coverage_verdicts():
    claims = [
        AtomicClaim(
            claim_id="C1",
            claim_text="A2A enables agent-to-agent interoperability across enterprise systems.",
            section="Findings",
            citation_markers=["E1"],
        ),
        AtomicClaim(
            claim_id="C2",
            claim_text="The system eliminates every factual error in all generated research reports.",
            section="Risks",
            citation_markers=["E2"],
        ),
    ]
    verdicts = [
        RedVerdict(
            claim_id=claims[0].claim_id,
            verdict="supported",
            issue_type="none",
            severity="low",
            reason="Supported.",
            suggested_action="VERIFY",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id=claims[1].claim_id,
            verdict="unsupported",
            issue_type="overclaim",
            severity="high",
            reason="Unsupported overclaim.",
            suggested_action="MODIFY",
            confidence=0.8,
        ),
    ]

    density = build_section_unsupported_density(claims=claims, verdicts=verdicts)
    coverage_verdicts = build_coverage_verdicts(
        coverage_trace=build_coverage_trace(),
        final_report_coverage_map=build_coverage_map(),
        claims=claims,
        verdicts=verdicts,
    )

    assert density["Findings"] == 0.0
    assert density["Risks"] == 1.0
    verdict_by_coverage = {
        item["coverage_id"]: item["support_status"] for item in coverage_verdicts
    }
    assert verdict_by_coverage["COV_001"] == "supported"
    assert verdict_by_coverage["COV_002"] == "unsupported"


def test_build_red_blue_audit_includes_coverage_fields():
    audit = build_red_blue_audit(
        schema_version="red_blue_audit_v1",
        pipeline_version="test",
        run_id="run_test",
        red_blue_mode="lite",
        config_snapshot={},
        claims=[],
        bindings=[],
        rule_results=[],
        verdicts=[],
        revision_actions=[],
        before_report_path="before.md",
        after_report_path="after.md",
        status="success",
        latency_seconds=0.1,
        coverage_trace=build_coverage_trace(),
        final_report_coverage_map=build_coverage_map(),
    )

    assert audit["summary"]["coverage_aware"] is True
    assert audit["coverage_trace"]["high_priority_gaps"] == ["COV_002"]
    assert audit["final_report_coverage_map"]["sections"]
    assert audit["coverage_verdicts"]


@pytest.mark.asyncio
async def test_pipeline_writes_coverage_aware_audit(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    evidence_id = store.add_evidence(
        task_id="T1",
        query="a2a",
        source_url="https://example.com/a2a",
        title="A2A",
        chunk_text="A2A enables agent-to-agent interoperability across systems.",
        summary="A2A interoperability",
        search_provider="local_mock",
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
        metadata={"coverage_ids": ["COV_001"]},
    )
    report = f"## Findings\nA2A enables agent-to-agent interoperability.[E{evidence_id}]"

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config={
            "configurable": {
                "embedding_provider": "mock",
                "embedding_model": "mock",
                "embedding_fallback_provider": "mock",
                "red_blue_enabled": True,
                "red_blue_mode": "lite",
                "red_blue_max_claims": 10,
                "red_blue_max_claims_to_verify": 4,
                "red_blue_max_claims_to_revise": 2,
                "red_blue_verify_only_risky_claims": True,
            }
        },
        coverage_trace=build_coverage_trace(),
        final_report_coverage_map=build_coverage_map(),
    )

    assert result.audit["summary"]["coverage_aware"] is True
    assert result.audit["coverage_verdicts"]
    assert Path(result.artifact_dir, "red_blue_audit.json").exists()
