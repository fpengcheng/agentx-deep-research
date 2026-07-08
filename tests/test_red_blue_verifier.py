import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.deep_researcher import (
    _copy_red_blue_trace_artifacts,
    final_report_generation,
)
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.verifier.audit_writer import build_red_blue_audit
from open_deep_research.verifier.blue_agent import generate_revision_actions
from open_deep_research.verifier.claim_extractor import extract_claims
from open_deep_research.verifier.evidence_binder import bind_claims_to_evidence
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.rule_scanner import scan_claim_risks
from open_deep_research.verifier.schemas import (
    ActiveSearchRecord,
    ActiveSearchResult,
    AtomicClaim,
    BoundEvidence,
    ClaimEvidenceBinding,
    RedBlueResult,
    RedVerdict,
    RevisionAction,
    RuleScanResult,
)


class DummyFinalModel:
    async def ainvoke(self, messages):
        del messages
        return AIMessage(
            content=(
                "## Findings\n\n"
                "A2A is designed for agent-to-agent interoperability.[E1]\n\n"
                "MCP standardizes tool and context access for AI applications.[E2]"
            )
        )


class ChunkCitationFinalModel:
    def __init__(self, chunk_id: str):
        self.chunk_id = chunk_id

    async def ainvoke(self, messages):
        del messages
        return AIMessage(
            content=(
                "A2A is designed for agent-to-agent interoperability "
                f"[[cite:{self.chunk_id}]]."
            )
        )


def test_deep_researcher_copies_red_blue_artifacts_into_trace_dir(tmp_path: Path):
    artifact_dir = tmp_path / "red_blue"
    trace_dir = tmp_path / "trace"
    artifact_dir.mkdir()
    trace_dir.mkdir()
    for name in [
        "claims.json",
        "claim_evidence_bindings.json",
        "red_blue_audit.json",
        "active_search_trace.json",
    ]:
        (artifact_dir / name).write_text(f'{{"name":"{name}"}}', encoding="utf-8")

    copied = _copy_red_blue_trace_artifacts(
        red_blue_artifact_dir=str(artifact_dir),
        trace_dir=trace_dir,
    )

    assert set(copied) == {
        "claims.json",
        "claim_evidence_bindings.json",
        "red_blue_audit.json",
        "active_search_trace.json",
    }
    assert (trace_dir / "red_blue_audit.json").exists()
    assert (trace_dir / "claim_evidence_bindings.json").exists()
    assert not (trace_dir / "iterative_retrieval_trace.json").exists()


def _build_verifier_config(tmp_path: Path, **overrides) -> dict:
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


def test_claim_extractor_preserves_markers_and_offsets():
    report = (
        "# Report\n\n"
        "A2A is designed for agent-to-agent interoperability.[E1]\n\n"
        "MCP standardizes tool and context access for AI applications.[E2]"
    )

    claims = extract_claims(report, max_claims=10)

    assert len(claims) == 2
    assert claims[0].citation_markers == ["E1"]
    assert claims[0].start_char is not None
    assert claims[0].end_char is not None
    assert claims[1].citation_markers == ["E2"]


def test_claim_extractor_preserves_chunk_citation_markers():
    report = (
        "# Report\n\n"
        "Full-text RAG can cite exact chunks [[cite:DOC_1_C0000_abcd1234]]."
    )

    claims = extract_claims(report, max_claims=10)

    assert len(claims) == 1
    assert claims[0].citation_markers == ["DOC_1_C0000_abcd1234"]
    assert "[[cite:" not in claims[0].claim_text


def test_claim_extractor_classifies_v3_claim_types_and_risk():
    report = (
        "# Findings\n\n"
        "A2A differs from MCP because it focuses on agent interoperability.\n\n"
        "A2A was released in 2025 and improves handoff reliability by 25%."
    )

    claims = extract_claims(report, max_claims=10)

    assert claims[0].claim_type in {"comparison", "causal"}
    assert claims[0].risk_level == "high"
    assert claims[0].requires_citation is True
    assert claims[1].claim_type == "quantitative"
    assert claims[1].risk_level == "high"


def _seed_bound_chunk(store: EvidenceStore) -> EvidenceChunkRecord:
    document = DocumentRecord(
        document_id="DOC_BIND",
        canonical_url="https://example.com/bind",
        original_url="https://example.com/bind",
        title="Binding Source",
        domain="example.com",
        source_family="official_doc",
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash="hash-bind-doc",
        parser_version="test",
        citation_safe=True,
        source_quality_tier="high",
        language="en",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="DOC_BIND_C0000_abcd1234",
        document_id=document.document_id,
        text="Chunk-level citation markers bind claims to exact full-text evidence.",
        section_title="Binding",
        token_count=9,
        chunk_hash="hash-bind-chunk",
        created_at="2026-06-08T00:00:00+00:00",
    )
    store.write_document(document)
    store.write_chunks([chunk])
    return chunk


@pytest.mark.asyncio
async def test_evidence_binder_uses_marker_then_embedding(tmp_path: Path):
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
    store.add_evidence(
        task_id="T2",
        query="mcp",
        source_url="https://example.com/mcp",
        title="MCP",
        chunk_text="MCP standardizes tools and resources for AI applications.",
        summary="MCP standardization",
        search_provider_chain=["tavily"],
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="writer selected",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=True,
        relevance_score=0.7,
        mmr_score=0.6,
        embedding_path=None,
        score=0.8,
    )

    claims = extract_claims(
        "A2A is designed for agent-to-agent interoperability.[E1]\n\n"
        "MCP standardizes tool and context access for AI applications.",
        max_claims=10,
    )
    claims[0].citation_markers = [f"E{first_id}"]

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=Configuration.from_runnable_config(_build_verifier_config(tmp_path)),
    )

    assert bindings[0].binding_method == "citation_marker"
    assert bindings[0].bound_evidence[0].evidence_id == f"E{first_id}"
    assert bindings[1].binding_method == "legacy_evidence"


@pytest.mark.asyncio
async def test_evidence_binder_resolves_chunk_citation_marker(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = _seed_bound_chunk(store)
    claims = extract_claims(
        f"Chunk-level citation markers bind claims [[cite:{chunk.chunk_id}]].",
        max_claims=10,
    )

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=Configuration.from_runnable_config(_build_verifier_config(tmp_path)),
    )

    assert bindings[0].binding_method == "citation_marker"
    assert bindings[0].missing_citations == []
    assert bindings[0].bound_evidence[0].evidence_id == chunk.chunk_id
    assert bindings[0].bound_evidence[0].source_url == "https://example.com/bind"


@pytest.mark.asyncio
async def test_evidence_binder_uses_chunk_retriever_fallback(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = _seed_bound_chunk(store)
    claims = extract_claims(
        "Chunk-level citation markers bind claims to exact full-text evidence.",
        max_claims=10,
    )

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=Configuration.from_runnable_config(
            _build_verifier_config(
                tmp_path,
                enable_chunk_level_evidence=True,
                enable_hybrid_retrieval=True,
            )
        ),
    )

    assert bindings[0].binding_method == "chunk_retriever"
    assert bindings[0].bound_evidence[0].evidence_id == chunk.chunk_id
    assert bindings[0].bound_evidence[0].document_id == chunk.document_id
    assert bindings[0].bound_evidence[0].citation_safe is True
    assert bindings[0].bound_evidence[0].source_quality_tier == "high"
    assert bindings[0].bound_evidence[0].language == "en"
    assert bindings[0].bound_evidence[0].citation_anchor["chunk_id"] == chunk.chunk_id
    trace = store.export_rag_trace("verifier_chunk_binding")
    assert trace["counts"]["retrieval_events"] == 1
    assert trace["retrieval_events"][0]["task_id"] == f"claim:{claims[0].claim_id}"


@pytest.mark.asyncio
async def test_red_blue_persists_chunk_claim_support(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = _seed_bound_chunk(store)
    run_id = "run-claim-support"
    report = f"Chunk-level citations bind claims to exact evidence [[cite:{chunk.chunk_id}]]."

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=_build_verifier_config(tmp_path, thread_id=run_id),
    )

    persisted_claims = store.get_claims(run_id)
    persisted_supports = store.get_claim_supports_for_run(run_id)

    assert result.audit["status"] == "success"
    assert persisted_claims
    assert persisted_supports
    assert persisted_supports[0].chunk_id == chunk.chunk_id
    assert persisted_supports[0].binding_method == "citation_marker"
    assert persisted_supports[0].evidence_context_window
    assert persisted_supports[0].repair_round == 0
    assert persisted_supports[0].pre_repair_label == "supported"
    assert persisted_supports[0].post_repair_label == "supported"
    assert persisted_supports[0].metadata["evidence_id"] == chunk.chunk_id
    assert persisted_supports[0].metadata["document_id"] == chunk.document_id
    assert persisted_supports[0].metadata["citation_safe"] is True
    assert persisted_supports[0].metadata["source_quality_tier"] == "high"
    assert persisted_supports[0].metadata["language"] == "en"
    assert persisted_supports[0].metadata["citation_anchor"]["chunk_id"] == chunk.chunk_id
    assert persisted_supports[0].metadata["citation_alignment_status"] == "aligned_to_marker"
    assert persisted_supports[0].metadata["source_compliance_status"] == "compliant"
    assert persisted_supports[0].metadata["source_compliance_reasons"] == []


def test_rule_scanner_flags_citation_unsafe_low_quality_sources():
    claim = AtomicClaim(
        claim_id="C_SOURCE",
        claim_text="A weak source supports this claim.",
        citation_markers=["CHUNK_LOW"],
    )
    binding = ClaimEvidenceBinding(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        binding_method="chunk_retriever",
        bound_evidence=[
            BoundEvidence(
                evidence_id="CHUNK_LOW",
                chunk_text="Weak source evidence.",
                citation_safe=False,
                source_quality_score=0.2,
                selected_for_writer=True,
            )
        ],
    )

    result = scan_claim_risks([claim], [binding])[0]

    assert "citation_unsafe_source" in result.flags
    assert "low_source_quality" in result.flags


def test_red_blue_audit_reports_binding_and_repair_metrics():
    claims = [
        AtomicClaim(claim_id="C1", claim_text="Claim one", citation_markers=["CHUNK_1"]),
        AtomicClaim(claim_id="C2", claim_text="Claim two"),
        AtomicClaim(claim_id="C3", claim_text="Claim three"),
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="Claim one",
            binding_method="citation_marker",
            bound_evidence=[BoundEvidence(evidence_id="CHUNK_1", chunk_text="Evidence one")],
        ),
        ClaimEvidenceBinding(
            claim_id="C2",
            claim_text="Claim two",
            binding_method="active_search",
            bound_evidence=[BoundEvidence(evidence_id="E2", chunk_text="Evidence two")],
        ),
        ClaimEvidenceBinding(
            claim_id="C3",
            claim_text="Claim three",
            binding_method="none",
            bound_evidence=[],
        ),
    ]
    initial_verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="before",
            suggested_action="DELETE",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="weakly_supported",
            issue_type="weak_evidence",
            severity="medium",
            reason="before",
            suggested_action="MODIFY",
            confidence=0.7,
        ),
        RedVerdict(
            claim_id="C3",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="before",
            suggested_action="DELETE",
            confidence=0.9,
        ),
    ]
    final_verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="low",
            reason="after",
            suggested_action="VERIFY",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="weakly_supported",
            issue_type="weak_evidence",
            severity="medium",
            reason="after",
            suggested_action="MODIFY",
            confidence=0.7,
        ),
        RedVerdict(
            claim_id="C3",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="after",
            suggested_action="DELETE",
            confidence=0.9,
        ),
    ]
    actions = [
        RevisionAction(claim_id="C1", action="VERIFY", reason="ok"),
        RevisionAction(claim_id="C2", action="MODIFY", new_text="Hedged claim two", reason="hedge"),
        RevisionAction(claim_id="C3", action="DELETE", reason="delete"),
    ]

    audit = build_red_blue_audit(
        schema_version="test",
        pipeline_version="test",
        run_id="run-audit",
        red_blue_mode="standard",
        config_snapshot={},
        claims=claims,
        bindings=bindings,
        rule_results=[],
        verdicts=final_verdicts,
        revision_actions=actions,
        before_report_path="before.md",
        after_report_path="after.md",
        status="success",
        latency_seconds=0.1,
        active_search_result=ActiveSearchResult(
            enabled=True,
            total_candidate_claims=1,
            searched_claims=1,
            records=[
                ActiveSearchRecord(
                    claim_id="C1",
                    query="Claim one",
                    retrieval_status="success",
                    new_evidence_ids=["E10"],
                    source_stage="claim_level_gap_repair",
                )
            ],
        ),
        initial_verdicts=initial_verdicts,
        initial_revision_actions=actions,
    )

    summary = audit["summary"]
    assert summary["claims_bound_by_marker"] == 1
    assert summary["claims_bound_by_active_search"] == 1
    assert summary["claims_without_binding"] == 1
    assert summary["unsupported_before_repair"] == 2
    assert summary["unsupported_after_repair"] == 1
    assert summary["weakly_supported_before_repair"] == 1
    assert summary["weakly_supported_after_repair"] == 1
    assert summary["claims_deleted"] == 1
    assert summary["claims_downgraded"] == 1
    assert summary["claims_repaired_with_new_evidence"] == 1
    assert summary["gap_repair_attempt_count"] == 1
    assert summary["gap_repair_success_count"] == 1
    assert summary["gap_repair_success_rate"] == 1.0


def test_blue_actions_include_v3_required_action_vocabulary():
    claims = [
        AtomicClaim(claim_id="C1", claim_text="Supported claim."),
        AtomicClaim(claim_id="C2", claim_text="Weak claim.", citation_markers=["CHUNK_2"]),
        AtomicClaim(claim_id="C3", claim_text="Unsupported claim."),
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="Supported claim.",
            bound_evidence=[BoundEvidence(evidence_id="CHUNK_1", chunk_text="Evidence.")],
            binding_method="citation_marker",
        ),
        ClaimEvidenceBinding(
            claim_id="C2",
            claim_text="Weak claim.",
            bound_evidence=[BoundEvidence(evidence_id="CHUNK_2", chunk_text="Weak evidence.")],
            binding_method="chunk_retriever",
        ),
        ClaimEvidenceBinding(
            claim_id="C3",
            claim_text="Unsupported claim.",
            bound_evidence=[],
            binding_method="none",
        ),
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="ok",
            suggested_action="VERIFY",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="weakly_supported",
            issue_type="partial_support",
            severity="medium",
            reason="weak",
            suggested_action="MODIFY",
            confidence=0.6,
        ),
        RedVerdict(
            claim_id="C3",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="missing",
            suggested_action="DELETE",
            confidence=0.9,
        ),
    ]

    actions = generate_revision_actions(
        claims=claims,
        bindings=bindings,
        verdicts=verdicts,
        max_claims_to_revise=3,
    )

    assert [action.required_action for action in actions] == [
        "keep_with_citation",
        "downgrade_claim",
        "delete_claim",
    ]


def test_blue_actions_add_citation_for_supported_uncited_claim():
    claims = [
        AtomicClaim(
            claim_id="C1",
            claim_text="A2A supports agent discovery.",
            requires_citation=True,
        )
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="A2A supports agent discovery.",
            bound_evidence=[
                BoundEvidence(
                    evidence_id="DOC_A2A_C0000",
                    chunk_text="A2A uses agent cards for discovery.",
                )
            ],
            binding_method="chunk_retriever",
        )
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="Bound evidence supports the claim.",
            suggested_action="VERIFY",
            confidence=0.9,
        )
    ]

    actions = generate_revision_actions(
        claims=claims,
        bindings=bindings,
        verdicts=verdicts,
        max_claims_to_revise=0,
    )

    assert actions[0].action == "ADD_CITATION"
    assert actions[0].required_action == "keep_with_citation"
    assert actions[0].evidence_ids == ["DOC_A2A_C0000"]


def test_blue_actions_add_only_top_claim_local_citations():
    claims = [
        AtomicClaim(
            claim_id="C1",
            claim_text="A2A supports agent discovery.",
            requires_citation=True,
        )
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="A2A supports agent discovery.",
            bound_evidence=[
                BoundEvidence(
                    evidence_id="DOC_LOW_C0000",
                    chunk_text="Low quality evidence.",
                    citation_safe=False,
                    relevance_score=0.99,
                    source_quality_score=0.2,
                ),
                BoundEvidence(
                    evidence_id="DOC_TOP_C0000",
                    chunk_text="Best evidence.",
                    citation_safe=True,
                    relevance_score=0.9,
                    source_quality_score=0.95,
                ),
                BoundEvidence(
                    evidence_id="DOC_SECOND_C0000",
                    chunk_text="Second best evidence.",
                    citation_safe=True,
                    relevance_score=0.8,
                    source_quality_score=0.9,
                ),
                BoundEvidence(
                    evidence_id="DOC_THIRD_C0000",
                    chunk_text="Third evidence.",
                    citation_safe=True,
                    relevance_score=0.7,
                    source_quality_score=0.85,
                ),
            ],
            binding_method="chunk_retriever",
        )
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="Bound evidence supports the claim.",
            suggested_action="VERIFY",
            confidence=0.9,
        )
    ]

    actions = generate_revision_actions(
        claims=claims,
        bindings=bindings,
        verdicts=verdicts,
        max_claims_to_revise=0,
    )

    assert actions[0].action == "ADD_CITATION"
    assert actions[0].evidence_ids == ["DOC_TOP_C0000", "DOC_SECOND_C0000"]


def test_blue_actions_repair_unsupported_before_adding_citation():
    claims = [
        AtomicClaim(
            claim_id="C1",
            claim_text="Unsupported claim.",
            requires_citation=True,
        ),
        AtomicClaim(
            claim_id="C2",
            claim_text="Contradicted claim.",
            requires_citation=True,
        ),
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="Unsupported claim.",
            bound_evidence=[
                BoundEvidence(evidence_id="DOC_WEAK_C0000", chunk_text="Weak evidence.")
            ],
            binding_method="chunk_retriever",
        ),
        ClaimEvidenceBinding(
            claim_id="C2",
            claim_text="Contradicted claim.",
            bound_evidence=[
                BoundEvidence(
                    evidence_id="DOC_REFUTE_C0000",
                    chunk_text="Evidence refutes the claim.",
                )
            ],
            binding_method="chunk_retriever",
        ),
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="Evidence does not establish the claim.",
            suggested_action="ADD_CITATION",
            confidence=0.7,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="contradicted",
            issue_type="contradicted",
            severity="high",
            reason="Evidence contradicts the claim.",
            suggested_action="ADD_CITATION",
            confidence=0.9,
        ),
    ]

    actions = generate_revision_actions(
        claims=claims,
        bindings=bindings,
        verdicts=verdicts,
        max_claims_to_revise=2,
    )

    assert [action.action for action in actions] == ["MODIFY", "DELETE"]
    assert actions[0].required_action == "downgrade_claim"
    assert actions[1].required_action == "delete_claim"


def test_blue_revision_budget_ignores_verify_and_citation_actions():
    claims = [
        AtomicClaim(claim_id="C1", claim_text="Supported with citation.", citation_markers=["DOC_1"]),
        AtomicClaim(claim_id="C2", claim_text="Supported missing citation."),
        AtomicClaim(claim_id="C3", claim_text="Unsupported."),
    ]
    bindings = [
        ClaimEvidenceBinding(
            claim_id="C1",
            claim_text="Supported with citation.",
            bound_evidence=[BoundEvidence(evidence_id="DOC_1", chunk_text="Evidence.")],
            binding_method="citation_marker",
        ),
        ClaimEvidenceBinding(
            claim_id="C2",
            claim_text="Supported missing citation.",
            bound_evidence=[BoundEvidence(evidence_id="DOC_2", chunk_text="Evidence.")],
            binding_method="chunk_retriever",
        ),
        ClaimEvidenceBinding(
            claim_id="C3",
            claim_text="Unsupported.",
            bound_evidence=[],
            binding_method="none",
        ),
    ]
    verdicts = [
        RedVerdict(
            claim_id="C1",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="ok",
            suggested_action="VERIFY",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id="C2",
            verdict="supported",
            issue_type="none",
            severity="none",
            reason="ok",
            suggested_action="VERIFY",
            confidence=0.9,
        ),
        RedVerdict(
            claim_id="C3",
            verdict="unsupported",
            issue_type="no_evidence",
            severity="high",
            reason="missing",
            suggested_action="DELETE",
            confidence=0.9,
        ),
    ]

    actions = generate_revision_actions(
        claims=claims,
        bindings=bindings,
        verdicts=verdicts,
        max_claims_to_revise=1,
    )

    assert [action.action for action in actions] == ["VERIFY", "ADD_CITATION", "DELETE"]


@pytest.mark.asyncio
async def test_evidence_binder_batches_embedding_fallback(tmp_path: Path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.add_evidence(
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
    store.add_evidence(
        task_id="T2",
        query="mcp",
        source_url="https://example.com/mcp",
        title="MCP",
        chunk_text="MCP standardizes tools and resources for AI applications.",
        summary="MCP standardization",
        search_provider_chain=["tavily"],
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="writer selected",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=True,
        relevance_score=0.7,
        mmr_score=0.6,
        embedding_path=None,
        score=0.8,
    )
    claims = extract_claims(
        "A2A is designed for agent-to-agent interoperability.\n\n"
        "MCP standardizes tool and context access for AI applications.",
        max_claims=10,
    )
    embed_calls = {"count": 0}

    async def fake_embed_with_fallback(*, texts, primary_provider, fallback_provider):
        del primary_provider, fallback_provider
        embed_calls["count"] += 1
        vectors = []
        for text in texts:
            lowered = text.lower()
            if "a2a" in lowered:
                vectors.append([1.0, 0.0])
            elif "mcp" in lowered:
                vectors.append([0.0, 1.0])
            else:
                vectors.append([0.5, 0.5])
        return vectors, {"embedding_mode": "mock"}

    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.create_embedding_provider",
        lambda _config: object(),
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.create_fallback_embedding_provider",
        lambda _config: object(),
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.embed_with_fallback",
        fake_embed_with_fallback,
    )

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=Configuration.from_runnable_config(_build_verifier_config(tmp_path)),
    )

    assert embed_calls["count"] == 1
    assert [binding.binding_method for binding in bindings] == [
        "legacy_evidence",
        "legacy_evidence",
    ]


@pytest.mark.asyncio
async def test_pipeline_fallback_writes_failed_audit(tmp_path: Path, monkeypatch):
    config = _build_verifier_config(tmp_path)

    async def async_boom(*_args, **_kwargs):
        raise RuntimeError("claim extraction failed")

    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.extract_claims_for_verifier",
        async_boom,
    )

    result = await run_red_blue_verifier(
        report="A2A is designed for agent-to-agent interoperability.",
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=config,
    )

    assert result.after_report == result.before_report
    assert result.audit["status"] == "failed"
    assert "claim extraction failed" in result.audit["error"]
    assert Path(result.artifact_dir, "red_blue_audit.json").exists()
    assert Path(result.artifact_dir, "claims.json").exists()
    assert Path(result.artifact_dir, "claim_evidence_bindings.json").exists()
    active_trace = json.loads(
        Path(result.artifact_dir, "active_search_trace.json").read_text(
            encoding="utf-8"
        )
    )
    iterative_trace = json.loads(
        Path(result.artifact_dir, "iterative_retrieval_trace.json").read_text(
            encoding="utf-8"
        )
    )
    assert active_trace["budget"]["stop_reason"] == "pipeline_failed_before_trace"
    assert iterative_trace["stop_reason"] == "pipeline_failed_before_trace"


@pytest.mark.asyncio
async def test_pipeline_timeout_writes_failed_audit(tmp_path: Path, monkeypatch):
    config = _build_verifier_config(
        tmp_path,
        red_blue_timeout_seconds=1,
    )

    async def slow_claim_extraction(*_args, **_kwargs):
        await asyncio.sleep(2)
        return []

    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.extract_claims_for_verifier",
        slow_claim_extraction,
    )

    result = await run_red_blue_verifier(
        report="A2A is designed for agent-to-agent interoperability.",
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=config,
    )

    assert result.after_report == result.before_report
    assert result.audit["status"] == "failed"
    assert "timed out during claim_extraction" in result.audit["error"]
    assert Path(result.artifact_dir, "red_blue_audit.json").exists()
    assert Path(result.artifact_dir, "claims.json").exists()
    active_trace = json.loads(
        Path(result.artifact_dir, "active_search_trace.json").read_text(
            encoding="utf-8"
        )
    )
    iterative_trace = json.loads(
        Path(result.artifact_dir, "iterative_retrieval_trace.json").read_text(
            encoding="utf-8"
        )
    )
    assert active_trace["budget"]["stop_reason"] == "pipeline_failed_before_trace"
    assert iterative_trace["stop_reason"] == "pipeline_failed_before_trace"


@pytest.mark.asyncio
async def test_pipeline_timeout_preserves_partial_claim_support(
    tmp_path: Path,
    monkeypatch,
):
    run_id = "partial-timeout-run"
    config = _build_verifier_config(
        tmp_path,
        thread_id=run_id,
        red_blue_mode="full",
        red_blue_timeout_seconds=1,
    )
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = _seed_bound_chunk(store)
    claim = AtomicClaim(
        claim_id="CLAIM_TIMEOUT",
        claim_text="A2A is designed for agent-to-agent interoperability.",
        citation_markers=[chunk.chunk_id],
        risk_level="high",
        requires_citation=True,
    )
    binding = ClaimEvidenceBinding(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        binding_method="chunk_marker",
        bound_evidence=[
            BoundEvidence(
                evidence_id=chunk.chunk_id,
                source_url="https://example.com/bind",
                title="Bound Source",
                chunk_text=chunk.text,
                selected_stage="writer",
                selected_for_writer=True,
            )
        ],
    )
    rule = RuleScanResult(
        claim_id=claim.claim_id,
        flags=[],
        risk_score=0.1,
        need_llm_review=False,
    )
    verdict = RedVerdict(
        claim_id=claim.claim_id,
        verdict="supported",
        issue_type="none",
        severity="low",
        reason="Bound chunk supports the claim.",
        suggested_action="keep",
        confidence=0.9,
    )

    async def fake_extract(*_args, **_kwargs):
        return [claim]

    async def fake_bind(*_args, **_kwargs):
        return [binding]

    async def fake_review(*_args, **_kwargs):
        return [verdict]

    async def slow_iterative(*_args, **_kwargs):
        await asyncio.sleep(2)
        return None

    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.extract_claims_for_verifier",
        fake_extract,
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.bind_claims_to_evidence",
        fake_bind,
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.scan_claim_risks",
        lambda *_args, **_kwargs: [rule],
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.review_claims_with_red_agent",
        fake_review,
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.run_iterative_retrieval",
        slow_iterative,
    )

    result = await run_red_blue_verifier(
        report=f"{claim.claim_text} [[cite:{chunk.chunk_id}]]",
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=config,
    )

    artifact_dir = Path(result.artifact_dir)
    claims_payload = json.loads((artifact_dir / "claims.json").read_text())
    bindings_payload = json.loads(
        (artifact_dir / "claim_evidence_bindings.json").read_text()
    )
    verdicts_payload = json.loads((artifact_dir / "red_verdicts.json").read_text())
    supports = EvidenceStore(str(tmp_path / "evidence.db")).get_claim_supports_for_run(
        run_id
    )

    assert result.audit["status"] == "failed"
    assert "timed out during iterative_retrieval" in result.audit["error"]
    assert claims_payload[0]["claim_id"] == claim.claim_id
    assert bindings_payload[0]["binding_method"] == "chunk_marker"
    assert verdicts_payload[0]["verdict"] == "supported"
    assert len(supports) == 1
    assert supports[0].claim_id == claim.claim_id
    assert supports[0].chunk_id == chunk.chunk_id


@pytest.mark.asyncio
async def test_pipeline_succeeds_without_llm_when_claims_are_low_risk(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    first_id = store.add_evidence(
        task_id="T1",
        query="a2a",
        source_url="https://example.com/a2a",
        title="A2A",
        chunk_text="A2A is designed for agent-to-agent interoperability across systems.",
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
    config = _build_verifier_config(tmp_path)
    report = f"A2A is designed for agent-to-agent interoperability.[E{first_id}]"

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config=config,
    )

    assert result.audit["status"] == "success"
    assert result.after_report == report
    assert Path(result.artifact_dir, "claims.json").exists()
    assert Path(result.artifact_dir, "active_search_trace.json").exists()
    assert Path(result.artifact_dir, "iterative_retrieval_trace.json").exists()


@pytest.mark.asyncio
async def test_final_report_generation_uses_after_report_when_verifier_enabled(tmp_path):
    state = {
        "messages": [HumanMessage(content="generate report")],
        "notes": ["baseline note"],
        "raw_notes": ["baseline raw note"],
    }
    config = _build_verifier_config(tmp_path)

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyFinalModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ), patch(
        "open_deep_research.deep_researcher.run_red_blue_verifier",
        return_value=RedBlueResult(
            before_report="before",
            after_report="after",
            audit={"status": "success"},
            artifact_dir=str(tmp_path / "audits" / "run_1"),
        ),
    ):
        result = await final_report_generation(state, config)

    assert result["final_report"] == "after"
    assert result["red_blue_audit"]["status"] == "success"
    assert result["red_blue_after_report_path"].endswith("/after_report.md")


@pytest.mark.asyncio
async def test_final_report_generation_continues_after_failed_verifier_result(
    tmp_path: Path,
):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    chunk = _seed_bound_chunk(store)
    artifact_dir = tmp_path / "audits" / "run_failed"
    artifact_dir.mkdir(parents=True)
    for name, payload in {
        "red_blue_audit.json": {"status": "failed", "error": "timeout"},
        "claims.json": [],
        "claim_evidence_bindings.json": [],
        "rule_flags.json": [],
        "red_verdicts.json": [],
        "revision_actions.json": [],
        "active_search_trace.json": {
            "enabled": True,
            "total_candidate_claims": 0,
            "searched_claims": 0,
            "records": [],
            "budget": {"stop_reason": "pipeline_failed_before_trace"},
        },
        "iterative_retrieval_trace.json": {
            "enabled": True,
            "total_rounds": 0,
            "total_searched_claims": 0,
            "stop_reason": "pipeline_failed_before_trace",
            "rounds": [],
        },
    }.items():
        (artifact_dir / name).write_text(json.dumps(payload), encoding="utf-8")

    async def failed_verifier(*_args, **_kwargs):
        after_report = (
            "A2A is designed for agent-to-agent interoperability "
            f"[[cite:{chunk.chunk_id}]]."
        )
        return RedBlueResult(
            before_report="before",
            after_report=after_report,
            audit={"status": "failed", "error": "timeout"},
            artifact_dir=str(artifact_dir),
        )

    config = _build_verifier_config(
        tmp_path,
        dag_trace_dir=str(tmp_path / "trace"),
        evidence_store_path=str(tmp_path / "evidence.db"),
        enable_claim_bound_writer=True,
        enable_rag_metrics_export=True,
        enable_run_manifest=False,
        enable_insight_layer=False,
        save_results=False,
    )
    state = {
        "messages": [HumanMessage(content="generate report")],
        "notes": ["baseline note"],
        "raw_notes": ["baseline raw note"],
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=ChunkCitationFinalModel(chunk.chunk_id),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ), patch(
        "open_deep_research.deep_researcher.run_red_blue_verifier",
        failed_verifier,
    ):
        result = await final_report_generation(state, config)

    trace_dir = tmp_path / "trace"
    citation_trace = json.loads(
        (trace_dir / "citation_render_trace.json").read_text(encoding="utf-8")
    )
    rag_metrics = json.loads((trace_dir / "rag_metrics.json").read_text())

    assert result["red_blue_audit"]["status"] == "failed"
    assert "Chunk Sources" in result["final_report"]
    assert citation_trace["citation_marker_count"] == 1
    assert citation_trace["valid_citation_marker_count"] == 1
    assert rag_metrics["citation_marker_count"] == 1
    assert (trace_dir / "red_blue_audit.json").exists()
    assert (trace_dir / "active_search_trace.json").exists()
