import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.retrieval import (
    EvidenceEvaluator,
    HybridChunkRetriever,
    QueryConstraint,
    RetrievalRankingProfile,
    SourceRequirement,
    infer_query_constraint,
    load_named_source_policy,
    normalize_minmax,
    normalize_rank_based,
)
from open_deep_research.retrieval.source_policy import (
    document_source_filter_reasons,
)


def _document(document_id: str, source_family: str) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family=source_family,
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
    )


def _chunk(chunk_id: str, document_id: str, text: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        token_count=len(text.split()),
        chunk_hash=f"hash-{chunk_id}",
        created_at="2026-06-08T00:00:00+00:00",
    )


def test_evidence_evaluator_scores_source_quality_and_support_potential():
    official = _document("DOC_OFFICIAL", "official_doc")
    unknown = _document("DOC_UNKNOWN", "unknown")
    rich_chunk = _chunk(
        "C_RICH",
        official.document_id,
        "A 2026 official report states that claim support metrics improve traceability.",
    )
    thin_chunk = _chunk("C_THIN", unknown.document_id, "Brief note.")

    results = EvidenceEvaluator().evaluate_chunks(
        task_brief="claim support metrics traceability",
        chunks=[rich_chunk, thin_chunk],
        documents_by_id={
            official.document_id: official,
            unknown.document_id: unknown,
        },
    )

    assert results[0].source_quality_score > results[1].source_quality_score
    assert results[0].support_potential_score > results[1].support_potential_score
    assert results[0].freshness_score == 1.0


def test_hybrid_retriever_applies_peer_reviewed_source_requirement(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    journal = _document("DOC_JOURNAL", "peer_reviewed_journal")
    preprint = _document("DOC_PREPRINT", "academic_preprint")
    journal_chunk = _chunk(
        "CHUNK_JOURNAL",
        journal.document_id,
        "Claim support metrics improve traceability in peer reviewed journal evidence.",
    )
    preprint_chunk = _chunk(
        "CHUNK_PREPRINT",
        preprint.document_id,
        "Claim support metrics improve traceability in preprint evidence.",
    )
    store.write_document(journal)
    store.write_document(preprint)
    store.write_chunks([journal_chunk, preprint_chunk])

    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
                "enable_hybrid_retrieval": True,
            }
        }
    )
    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="claim support metrics traceability",
        run_id="run_source_policy",
        task_id="T_SOURCE",
        source_requirement=SourceRequirement(require_peer_reviewed=True),
    )

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_JOURNAL"]
    assert matches[0].source_constraint_score > 0
    assert store.export_rag_trace("run_source_policy")["counts"]["chunk_scores"] == 1


def test_source_requirement_filters_citation_safe_quality_domain_and_language():
    document = _document("DOC_FILTER", "official_doc")
    document.citation_safe = False
    document.credibility_score = 0.4
    document.domain = "blog.example.com"
    document.language = "zh"

    requirement = SourceRequirement(
        require_official=True,
        citation_safe_only=True,
        min_source_quality=0.7,
        allowed_domains=["example.org"],
        denied_domains=["example.com"],
        allowed_languages=["en"],
    )

    assert document_source_filter_reasons(document, requirement) == [
        "citation_safe_required",
        "source_quality_too_low",
        "domain_not_allowed",
        "domain_denied",
        "language_not_allowed",
    ]


def test_ranking_normalizers_and_profile_selection(tmp_path):
    assert normalize_rank_based([10.0, 5.0, 1.0]) == pytest.approx([1.0, 2 / 3, 1 / 3])
    assert normalize_minmax([2.0, 4.0, 6.0]) == [0.0, 0.5, 1.0]

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_PROFILE", "official_doc")
    chunk = _chunk(
        "CHUNK_PROFILE",
        document.document_id,
        "Official source claim support metrics include 2026 benchmark details.",
    )
    store.write_document(document)
    store.write_chunks([chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE.value,
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
            }
        }
    )

    match = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="official source benchmark claim support",
        run_id="run-profile",
        task_id="T_PROFILE",
        limit=1,
    )[0]
    persisted_scores = store.get_chunk_scores_for_run("run-profile")

    assert match.final_score > 0
    assert "Official source hybrid profile" in match.rationale
    assert persisted_scores[0].ranking_profile == RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE.value
    assert persisted_scores[0].bm25_raw is not None
    assert persisted_scores[0].bm25_norm == persisted_scores[0].bm25_score
    assert persisted_scores[0].embedding_provider == "mock"
    assert persisted_scores[0].embedding_is_mock is True
    assert persisted_scores[0].normalization_method == "bm25_rank_based__embedding_minmax"
    assert persisted_scores[0].score_components["source_constraint"] > 0


def test_official_source_profile_rejects_low_constraint_chunks(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    trusted_document = _document("DOC_TRUSTED", "official_doc")
    weak_document = _document("DOC_WEAK", "official_doc")
    weak_document.source_constraint_score = 0.2
    trusted_chunk = _chunk(
        "CHUNK_TRUSTED",
        trusted_document.document_id,
        "Official protocol benchmark evidence supports the claim with details.",
    )
    weak_chunk = _chunk(
        "CHUNK_WEAK",
        weak_document.document_id,
        "Official protocol benchmark evidence supports the claim with details.",
    )
    store.write_document(trusted_document)
    store.write_document(weak_document)
    store.write_chunks([trusted_chunk, weak_chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE.value,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="official protocol benchmark evidence claim",
        run_id="run-official-reject",
        task_id="T_OFFICIAL_REJECT",
        limit=5,
    )
    persisted_scores = store.get_chunk_scores_for_run("run-official-reject")

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_TRUSTED"]
    assert [score.chunk_id for score in persisted_scores] == ["CHUNK_TRUSTED"]
    assert all(match.source_constraint_score >= 0.5 for match in matches)


def test_query_constraint_infers_official_recent_protocol_task():
    constraint = infer_query_constraint(
        query=(
            "Please explain the differences between Google's recently released "
            "A2A protocol and the MCP protocol."
        )
    )

    assert isinstance(constraint, QueryConstraint)
    assert constraint.requires_official_source is True
    assert constraint.requires_recent is True
    assert constraint.allowed_source_families == ["official_doc", "company_doc"]
    assert constraint.blocked_source_families == ["low_quality_web", "content_farm"]
    assert "official/protocol" in (constraint.rationale or "")
    assert constraint.to_source_requirement().require_official is True


def test_source_policy_yaml_configs_are_loadable():
    academic = load_named_source_policy("academic")
    official = load_named_source_policy("official")
    code = load_named_source_policy("code")
    web = load_named_source_policy("web_research")

    assert academic.allowed_source_families[:2] == [
        "peer_reviewed_journal",
        "academic_preprint",
    ]
    assert official.min_source_constraint_score == 0.7
    assert code.fallback_policy["allow_official_docs_if_repository_missing"] is True
    assert "web" in web.allowed_source_families
