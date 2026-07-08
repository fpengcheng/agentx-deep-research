from pathlib import Path

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.retrieval.chunk_retriever import EmbeddingInputTooLongError
from open_deep_research.verifier.claim_extractor import extract_claims_for_verifier
from open_deep_research.verifier.claim_query import VerificationQueryBuilder
from open_deep_research.verifier.evidence_binder import bind_claims_to_evidence
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import AtomicClaim


def _config(**overrides) -> Configuration:
    configurable = {
        "embedding_provider": "mock",
        "embedding_fallback_provider": "mock",
        "enable_chunk_level_evidence": True,
        "enable_hybrid_retrieval": True,
        "red_blue_enabled": True,
        "red_blue_mode": "lite",
    }
    configurable.update(overrides)
    return Configuration.from_runnable_config({"configurable": configurable})


def _document(document_id: str = "DOC_BIND") -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family="official_doc",
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        citation_safe=True,
        source_quality_tier="high",
        language="en",
    )


def _chunk(chunk_id: str, document_id: str, text: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        section_title="Binding",
        token_count=len(text.split()),
        chunk_hash=f"hash-{chunk_id}",
        created_at="2026-06-08T00:00:00+00:00",
    )


def test_verification_query_builder_truncates_long_claim():
    claim = AtomicClaim(
        claim_id="C1",
        claim_text=("Sentence one explains the protocol. " * 200).strip(),
    )
    query = VerificationQueryBuilder(
        dense_query_max_chars=1200,
        max_sentences=2,
        fts_max_terms=24,
    ).build(claim)

    assert query.original_length > query.dense_query_length
    assert query.dense_query_length <= 1200
    assert query.was_truncated is True
    assert query.fts_query
    assert len(query.fts_query_terms) <= 24


@pytest.mark.asyncio
async def test_binder_isolates_per_claim_retrieval_errors(tmp_path: Path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document()
    chunk = _chunk("DOC_BIND_C0001", document.document_id, "short safe evidence")
    store.write_document(document)
    store.write_chunks([chunk])
    claims = [
        AtomicClaim(claim_id="C1", claim_text="safe short claim"),
        AtomicClaim(claim_id="C2", claim_text="unsafe long claim"),
    ]

    def fake_retrieve(self, *, query, ranking_profile=None, purpose=None, **kwargs):
        del self, kwargs
        if "unsafe" in query:
            raise EmbeddingInputTooLongError(length=9000, max_length=1500, purpose=purpose)
        if ranking_profile == "fts_only":
            class Match:
                def __init__(self):
                    self.chunk = chunk
                    self.document = document
                    self.final_score = 0.9
            return [Match()]
        return []

    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.HybridChunkRetriever.retrieve",
        fake_retrieve,
    )

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=_config(red_blue_claim_binding_dense_rerank_enabled=False),
    )

    assert len(bindings) == 2
    assert bindings[0].status == "bound"
    assert bindings[0].binding_method in {"fts_candidate", "candidate_dense_rerank"}
    assert bindings[1].status in {"retrieval_error", "no_support"}
    assert bindings[1].errors


@pytest.mark.asyncio
async def test_binder_default_uses_bounded_fts_candidates_before_dense_rerank(tmp_path: Path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document()
    chunk = _chunk("DOC_BIND_C0001", document.document_id, "protocol traceability evidence")
    store.write_document(document)
    store.write_chunks([chunk])
    claim = AtomicClaim(claim_id="C1", claim_text="protocol traceability evidence")
    calls: list[tuple[str | None, str]] = []
    rerank_calls: list[int] = []

    def fake_retrieve(self, *, query, ranking_profile=None, purpose=None, **kwargs):
        del self, kwargs
        calls.append((ranking_profile, query))
        if ranking_profile == "fts_only":
            class Match:
                def __init__(self):
                    self.chunk = chunk
                    self.document = document
                    self.final_score = 0.88
            return [Match()]
        raise AssertionError(f"unexpected unbounded retrieval profile: {ranking_profile}")

    def fake_rerank(self, *, query, matches, limit, purpose=None):
        del self, query, purpose
        rerank_calls.append(len(matches))
        return matches[:limit]

    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.HybridChunkRetriever.retrieve",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.HybridChunkRetriever.rerank_matches_by_embedding",
        fake_rerank,
    )

    bindings = await bind_claims_to_evidence(
        claims=[claim],
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=_config(),
    )

    assert bindings[0].binding_method == "candidate_dense_rerank"
    assert bindings[0].status == "bound"
    assert calls == [("fts_only", "protocol traceability evidence")]
    assert rerank_calls == [1]


@pytest.mark.asyncio
async def test_binder_legacy_dense_profile_still_fts_fallbacks_in_binder(tmp_path: Path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document()
    chunk = _chunk("DOC_BIND_C0001", document.document_id, "protocol traceability evidence")
    store.write_document(document)
    store.write_chunks([chunk])
    claim = AtomicClaim(claim_id="C1", claim_text="protocol traceability evidence")
    calls: list[tuple[str | None, str]] = []

    def fake_retrieve(self, *, query, ranking_profile=None, purpose=None, **kwargs):
        del self, kwargs
        calls.append((ranking_profile, query))
        if ranking_profile == "fts_only":
            class Match:
                def __init__(self):
                    self.chunk = chunk
                    self.document = document
                    self.final_score = 0.88
            return [Match()]
        raise EmbeddingInputTooLongError(length=9000, max_length=1500, purpose=purpose)

    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.HybridChunkRetriever.retrieve",
        fake_retrieve,
    )

    bindings = await bind_claims_to_evidence(
        claims=[claim],
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=_config(red_blue_claim_binding_ranking_profile="hybrid_rrf_dense_80"),
    )

    assert bindings[0].binding_method == "fts_fallback"
    assert bindings[0].status == "bound"
    assert calls[0][0] == "hybrid_rrf_dense_80"
    assert calls[1][0] == "fts_only"


@pytest.mark.asyncio
async def test_verifier_persists_claims_before_binding_failure(tmp_path: Path, monkeypatch):
    report = "This is a long factual claim about a protocol architecture and ecosystem."

    async def failing_bind(*, claims, evidence_db_path, configurable, claim_scoped_candidate_rows=None):
        del claims, evidence_db_path, configurable, claim_scoped_candidate_rows
        raise RuntimeError("binding crashed")

    monkeypatch.setattr(
        "open_deep_research.verifier.pipeline.bind_claims_to_evidence",
        failing_bind,
    )

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config={"configurable": {"thread_id": "run-long-guard", "evidence_db_path": str(tmp_path / "evidence.db")}},
        final_report_coverage_map={
            "sections": [
                {
                    "section_title": "Introduction",
                    "coverage_ids": ["COV_PENDING"],
                }
            ]
        },
    )
    store = EvidenceStore(str(tmp_path / "evidence.db"))

    assert result.audit["status"] == "failed"
    persisted_claims = store.get_claims("run-long-guard")
    assert persisted_claims
    assert persisted_claims[0].metadata["coverage_ids"] == ["COV_PENDING"]
    assert persisted_claims[0].metadata["coverage_match_source"] == "section_map"
    assert persisted_claims[0].metadata["coverage_match_confidence"] == "medium"


@pytest.mark.asyncio
async def test_red_blue_audit_includes_claim_binding_summary(tmp_path: Path):
    report = "This is a supported protocol claim."
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(_document())
    store.write_chunks([_chunk("DOC_BIND_C0001", "DOC_BIND", "supported protocol claim")])

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=str(tmp_path / "evidence.db"),
        final_report_input_findings=None,
        config={"configurable": {"thread_id": "run-binding-summary", "evidence_db_path": str(tmp_path / "evidence.db")}},
    )

    assert "claim_binding_summary" in result.audit
    assert result.audit["claim_binding_summary"]["total_claims"] >= 1


@pytest.mark.asyncio
async def test_extract_claims_for_verifier_soft_trims_long_claims():
    report = ("Sentence one about protocol interoperability. " * 150).strip()

    claims = await extract_claims_for_verifier(
        report,
        max_claims=10,
        config={"configurable": {"red_blue_max_claim_chars": 500, "red_blue_max_claim_sentences": 2}},
    )

    assert claims
    assert max(len(claim.claim_text) for claim in claims) <= 500


def test_extract_claims_preserves_late_section_coverage_when_capped():
    report = (
        "# Intro\n\n"
        "Intro claim one explains the setting.\n\n"
        "Intro claim two adds context.\n\n"
        "Intro claim three adds more context.\n\n"
        "# Middle\n\n"
        "Middle claim one explains protocol differences.\n\n"
        "Middle claim two compares coordination models.\n\n"
        "Middle claim three explains trust boundaries.\n\n"
        "# Final Problems\n\n"
        "Final claim one explains interoperability problems.\n\n"
        "Final claim two explains multi-agent coordination problems.\n\n"
        "Final claim three explains security risks."
    )

    from open_deep_research.verifier.claim_extractor import extract_claims

    claims = extract_claims(report, max_claims=4)

    assert len(claims) == 4
    assert any(claim.section == "Final Problems" for claim in claims)
    assert any("interoperability problems" in claim.claim_text for claim in claims)


def test_extract_claims_samples_late_sections_when_section_count_exceeds_budget():
    sections = []
    for index in range(1, 21):
        sections.append(
            f"# Section {index}\n\n"
            f"Section {index} claim explains the protocol detail for topic {index}."
        )
    report = "\n\n".join(sections)

    from open_deep_research.verifier.claim_extractor import extract_claims

    claims = extract_claims(report, max_claims=4)

    assert len(claims) == 4
    assert claims[0].section == "Section 1"
    assert claims[-1].section == "Section 20"
    assert [claim.section for claim in claims] == [
        "Section 1",
        "Section 7",
        "Section 14",
        "Section 20",
    ]


def test_extract_claims_skips_reference_sections_and_source_style_lines():
    report = (
        "# Analysis\n\n"
        "A2A enables specialized agents to coordinate complex tasks.\n\n"
        "# 来源\n\n"
        "[1] Example Source: https://example.com/a2a\n\n"
        "资料来源：、、\n\n"
        "# Sources\n\n"
        "[2] Another Source: https://example.com/mcp"
    )

    from open_deep_research.verifier.claim_extractor import extract_claims

    claims = extract_claims(report, max_claims=10)

    assert len(claims) == 1
    assert claims[0].section == "Analysis"
