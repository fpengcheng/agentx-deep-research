import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.evidence.document_models import ChunkEmbeddingRecord
from open_deep_research.retrieval import (
    HybridChunkRetriever,
    RetrievalRankingProfile,
    normalize_minmax,
    normalize_rank_based,
    profile_uses_dense_candidates,
    reciprocal_rank_fusion_scores,
    title_entity_overlap_score,
)
from open_deep_research.retrieval import chunk_retriever as chunk_retriever_module
from open_deep_research.retrieval.source_policy import SourceRequirement
from open_deep_research.retrieval_text_fields import embedding_text_hash_for_chunk


def _document(
    document_id: str,
    source_family: str,
    *,
    source_constraint_score: float = 1.0,
    citation_safe: bool = False,
    source_quality_tier: str | None = None,
    language: str | None = None,
    title: str | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=title or document_id,
        domain="example.com",
        source_family=source_family,
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
        source_constraint_score=source_constraint_score,
        citation_safe=citation_safe,
        source_quality_tier=source_quality_tier,
        language=language,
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


def _config(profile: RetrievalRankingProfile | str) -> Configuration:
    return Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": str(profile),
            }
        }
    )


def test_ranking_profile_normalizers_are_stable():
    assert normalize_rank_based([10.0, 5.0, 1.0]) == pytest.approx(
        [1.0, 2 / 3, 1 / 3]
    )
    assert normalize_rank_based([1.0, 10.0, 5.0]) == pytest.approx(
        [1 / 3, 1.0, 2 / 3]
    )
    assert normalize_minmax([2.0, 4.0, 6.0]) == [0.0, 0.5, 1.0]
    assert normalize_minmax([3.0, 3.0]) == [1.0, 1.0]
    assert normalize_minmax([0.0, 0.0]) == [0.0, 0.0]
    assert reciprocal_rank_fusion_scores([10.0, 5.0], rrf_k=60) == pytest.approx(
        [1 / 61, 1 / 62]
    )
    assert reciprocal_rank_fusion_scores([5.0, 10.0], rrf_k=60) == pytest.approx(
        [1 / 62, 1 / 61]
    )
    assert title_entity_overlap_score(
        "ADAR1 binds to Dicer to cleave pre-miRNA",
        "ADAR1 Forms a Complex with Dicer to Promote MicroRNA Processing",
    ) > 0.20
    assert title_entity_overlap_score("unrelated alpha", "beta gamma") == 0.0
    assert profile_uses_dense_candidates(RetrievalRankingProfile.DENSE_ONLY) is True
    assert profile_uses_dense_candidates(RetrievalRankingProfile.FTS_ONLY) is False
    assert (
        profile_uses_dense_candidates(RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST)
        is False
    )
    assert (
        profile_uses_dense_candidates(
            RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST
        )
        is False
    )


def test_official_source_profile_persists_traceable_score_components(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_PROFILE", "official_doc")
    chunk = _chunk(
        "CHUNK_PROFILE",
        document.document_id,
        "Official protocol benchmark evidence supports source-grounded RAG metrics.",
    )
    store.write_document(document)
    store.write_chunks([chunk])

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE),
    ).retrieve(
        query="official protocol benchmark evidence",
        run_id="run-profile",
        task_id="T_PROFILE",
        limit=1,
    )
    persisted_scores = store.get_chunk_scores_for_run("run-profile")

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_PROFILE"]
    assert "Official source hybrid profile" in matches[0].rationale
    assert len(persisted_scores) == 1
    persisted = persisted_scores[0]
    assert persisted.ranking_profile == RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE.value
    assert persisted.bm25_raw is not None
    assert persisted.bm25_norm == persisted.bm25_score
    assert persisted.embedding_provider == "mock"
    assert persisted.embedding_is_mock is True
    assert persisted.normalization_method == "bm25_rank_based__embedding_minmax"
    assert persisted.score_components["bm25_norm"] == persisted.bm25_score
    assert persisted.score_components["embedding_norm"] == persisted.embedding_score
    assert persisted.score_components["source_constraint"] >= 0.5


def test_hybrid_retriever_raises_when_mock_fallback_is_disallowed(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_FALLBACK_FAIL", "web")
    chunk = _chunk(
        "CHUNK_FALLBACK_FAIL",
        document.document_id,
        "Dense retrieval should fail fast when real embeddings are unavailable.",
    )
    store.write_document(document)
    store.write_chunks([chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_api_key": None,
                "embedding_fallback_provider": "mock",
                "disable_embedding_when_mock": True,
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_CURRENT.value,
            }
        }
    )

    with pytest.raises(RuntimeError, match="resolved to mock embeddings"):
        HybridChunkRetriever(
            store=store,
            configurable=configurable,
        ).retrieve(
            query="embedding provider fallback metadata",
            run_id="run-fallback-fail",
            task_id="T_FALLBACK_FAIL",
            limit=1,
        )


def test_hybrid_retriever_records_embedding_fallback_trace_when_explicitly_allowed(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_FALLBACK", "web")
    chunk = _chunk(
        "CHUNK_FALLBACK",
        document.document_id,
        "Traceable hybrid retrieval records embedding provider fallback metadata.",
    )
    store.write_document(document)
    store.write_chunks([chunk])
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_api_key": None,
                "embedding_fallback_provider": "mock",
                "disable_embedding_when_mock": False,
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_CURRENT.value,
            }
        }
    )

    matches = HybridChunkRetriever(
        store=store,
        configurable=configurable,
    ).retrieve(
        query="embedding provider fallback metadata",
        run_id="run-fallback",
        task_id="T_FALLBACK",
        limit=1,
    )
    persisted = store.get_chunk_scores_for_run("run-fallback")[0]
    embeddings = store.get_chunk_embeddings(
        [matches[0].chunk.chunk_id],
        "mock",
        "deterministic-mock-64",
    )

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_FALLBACK"]
    assert persisted.embedding_provider == "mock"
    assert persisted.embedding_is_mock is True
    assert persisted.score_components["embedding_mode"] == "fallback"
    assert persisted.score_components["embedding_fallback_used"] is True
    assert "Missing embedding API key" in persisted.score_components["embedding_error"]
    assert persisted.score_components["embedding_model"] == "deterministic-mock-64"
    assert persisted.score_components["embedding_dimension"] == 64
    assert set(embeddings) == {"CHUNK_FALLBACK"}


def test_dense_candidate_path_can_retrieve_when_fts_misses(tmp_path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    target_document = _document("DOC_DENSE_TARGET", "web")
    distractor_document = _document("DOC_DENSE_DISTRACTOR", "web")
    target_chunk = _chunk(
        "CHUNK_DENSE_TARGET",
        target_document.document_id,
        "Alpha beta gamma evidence text without query terms.",
    )
    distractor_chunk = _chunk(
        "CHUNK_DENSE_DISTRACTOR",
        distractor_document.document_id,
        "Delta epsilon zeta unrelated text without query terms.",
    )
    store.write_document(target_document)
    store.write_document(distractor_document)
    store.write_chunks([target_chunk, distractor_chunk])

    async def fake_embed_query_and_chunks_with_cache(self, *, query, chunks):
        query_embedding = [1.0, 0.0]
        chunk_embeddings = []
        for chunk in chunks:
            if "Alpha beta gamma" in chunk.text:
                chunk_embeddings.append([1.0, 0.0])
            else:
                chunk_embeddings.append([0.0, 1.0])
        return (
            query_embedding,
            chunk_embeddings,
            {
                "embedding_mode": "unit",
                "embedding_provider": "unit",
                "embedding_model": "unit-2d",
                "embedding_dimension": 2,
                "embedding_fallback_used": False,
                "embedding_error": None,
                "embedding_cache_hits": 0,
                "embedding_cache_misses": len(chunks),
            },
        )

    monkeypatch.setattr(
        HybridChunkRetriever,
        "_embed_query_and_chunks_with_cache",
        fake_embed_query_and_chunks_with_cache,
    )
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_CURRENT.value,
            }
        }
    )

    matches = HybridChunkRetriever(
        store=store,
        configurable=configurable,
    ).retrieve(
        query="semantic needle",
        run_id="run-dense-only",
        task_id="T_DENSE_ONLY",
        limit=1,
    )
    persisted = store.get_chunk_scores_for_run("run-dense-only")[0]

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_DENSE_TARGET"]
    assert matches[0].matched_by == ["dense"]
    assert persisted.score_components["matched_by"] == ["dense"]
    assert persisted.embedding_provider == "unit"
    assert persisted.score_components["embedding_model"] == "unit-2d"


def test_dense_retrieval_reuses_cached_chunk_embeddings(tmp_path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    cached_document = _document("DOC_CACHE_A", "web")
    fresh_document = _document("DOC_CACHE_B", "web")
    cached_chunk = _chunk(
        "CHUNK_CACHE_A",
        cached_document.document_id,
        "alpha beta gamma cached chunk",
    )
    fresh_chunk = _chunk(
        "CHUNK_CACHE_B",
        fresh_document.document_id,
        "alpha beta gamma fresh chunk",
    )
    fresh_chunk.metadata["retrieval_text"] = {
        "embedding_text": "Document: cache test\nContent:\nenhanced fresh semantic payload",
        "embedding_text_hash": "fresh-enhanced-hash",
    }
    store.write_document(cached_document)
    store.write_document(fresh_document)
    store.write_chunks([cached_chunk, fresh_chunk])
    store.write_chunk_embeddings(
        [
            ChunkEmbeddingRecord(
                chunk_id="CHUNK_CACHE_A",
                embedding_provider="unit",
                embedding_model="unit-2d",
                embedding_dimension=2,
                vector=[1.0, 0.0],
                created_at="2026-06-11T00:00:00+00:00",
                embedding_text_hash=embedding_text_hash_for_chunk(cached_chunk),
            )
        ]
    )

    class FakeProvider:
        provider_name = "unit"
        model_name = "unit-2d"

        def __init__(self):
            self.embed_query_calls = 0
            self.embed_texts_payloads: list[list[str]] = []

        async def embed_query(self, query: str) -> list[float]:
            self.embed_query_calls += 1
            return [1.0, 0.0]

        async def embed_texts(self, texts: list[str]) -> list[list[float]]:
            self.embed_texts_payloads.append(list(texts))
            return [[1.0, 0.0] for _ in texts]

        async def aclose(self) -> None:
            return None

    provider = FakeProvider()
    monkeypatch.setattr(
        chunk_retriever_module,
        "create_embedding_provider",
        lambda configurable: provider,
    )
    monkeypatch.setattr(
        chunk_retriever_module,
        "_create_safe_fallback_embedding_provider",
        lambda configurable: provider,
    )

    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_api_key": "unit-test-key",
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.DENSE_ONLY.value,
            }
        }
    )

    HybridChunkRetriever(
        store=store,
        configurable=configurable,
    ).retrieve(
        query="semantic cache probe",
        run_id="run-cache",
        task_id="T_CACHE",
        event_id="EVT_CACHE",
        limit=2,
    )
    trace = store.export_rag_trace("run-cache")
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert provider.embed_query_calls == 1
    assert provider.embed_texts_payloads == [
        ["Document: cache test\nContent:\nenhanced fresh semantic payload"]
    ]
    assert retrieval_trace["embedding"]["cache_hit_count"] == 1
    assert retrieval_trace["embedding"]["cache_miss_count"] == 1


def test_chunk_embedding_cache_requires_matching_retrieval_text_hash(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_chunk_embeddings(
        [
            ChunkEmbeddingRecord(
                chunk_id="CHUNK_HASH",
                embedding_provider="unit",
                embedding_model="unit-2d",
                embedding_dimension=2,
                vector=[0.25, 0.75],
                created_at="2026-06-11T00:00:00+00:00",
                embedding_text_hash="hash-v1",
            )
        ]
    )

    assert store.get_chunk_embeddings(
        ["CHUNK_HASH"],
        "unit",
        "unit-2d",
        embedding_text_hashes={"CHUNK_HASH": "hash-v1"},
    ) == {"CHUNK_HASH": [0.25, 0.75]}
    assert store.get_chunk_embeddings(
        ["CHUNK_HASH"],
        "unit",
        "unit-2d",
        embedding_text_hashes={"CHUNK_HASH": "hash-v2"},
    ) == {}


def test_retriever_records_token_feature_boost_from_retrieval_text(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_TOKEN_FEATURE", "web", title="Benchmark notes")
    chunk = _chunk(
        "CHUNK_TOKEN_FEATURE",
        document.document_id,
        "Visible evidence omits the exact sparse query terms.",
    )
    chunk.metadata["retrieval_text"] = {
        "fts_text": "摘要 accuracy benchmark table",
        "token_features": {
            "important_tks": ["摘要", "summary"],
            "table_tks": ["accuracy", "benchmark"],
            "title_tks": ["benchmark"],
        },
    }
    store.write_document(document)
    store.write_chunks([chunk])

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.FTS_ONLY),
    ).retrieve(
        query="摘要 accuracy",
        run_id="run-token-feature",
        task_id="T_TOKEN_FEATURE",
        limit=1,
    )
    persisted = store.get_chunk_scores_for_run("run-token-feature")[0]

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_TOKEN_FEATURE"]
    assert matches[0].token_feature_score > 0
    assert persisted.score_components["token_feature_score"] > 0
    assert persisted.score_components["token_feature_reasons"]


def test_hybrid_with_reranker_profile_applies_llm_reorder_trace(tmp_path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    doc_a = _document("DOC_RERANK_A", "web", title="Alpha evidence")
    doc_b = _document("DOC_RERANK_B", "web", title="Beta evidence")
    chunk_a = _chunk("CHUNK_RERANK_A", doc_a.document_id, "alpha text")
    chunk_b = _chunk("CHUNK_RERANK_B", doc_b.document_id, "beta text")
    store.write_document(doc_a)
    store.write_document(doc_b)
    store.write_chunks([chunk_a, chunk_b])

    async def fake_embed_query_and_chunks_with_cache(self, *, query, chunks):
        del query
        return (
            [1.0, 0.0],
            [[1.0, 0.0] for _ in chunks],
            {
                "embedding_mode": "unit",
                "embedding_provider": "unit",
                "embedding_model": "unit-2d",
                "embedding_dimension": 2,
                "embedding_fallback_used": False,
                "embedding_error": None,
                "embedding_cache_hits": 0,
                "embedding_cache_misses": len(chunks),
            },
        )

    monkeypatch.setattr(
        HybridChunkRetriever,
        "_embed_query_and_chunks_with_cache",
        fake_embed_query_and_chunks_with_cache,
    )

    def fake_apply_llm_reranker(self, *, query, selected):
        del query
        return (
            [selected[1], selected[0]],
            chunk_retriever_module.LLMRerankTrace(
                applied=True,
                model="qwen-flash",
                top_n=2,
                excerpt_chars=260,
                raw_response="DOC_RERANK_B,DOC_RERANK_A",
                latency_seconds=0.123,
            ),
        )

    monkeypatch.setattr(
        HybridChunkRetriever,
        "_apply_llm_reranker",
        fake_apply_llm_reranker,
    )

    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
                "enable_hybrid_retrieval": True,
                "retrieval_ranking_profile": RetrievalRankingProfile.HYBRID_WITH_RERANKER.value,
                "enable_llm_reranker": True,
            }
        }
    )

    matches = HybridChunkRetriever(store=store, configurable=configurable).retrieve(
        query="alpha beta",
        run_id="run-rerank",
        task_id="T_RERANK",
        event_id="EVT_RERANK",
        limit=2,
    )
    trace = store.export_rag_trace("run-rerank")
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert [match.document.document_id for match in matches] == [
        "DOC_RERANK_B",
        "DOC_RERANK_A",
    ]
    assert retrieval_trace["llm_reranker"]["applied"] is True
    assert retrieval_trace["llm_reranker"]["model"] == "qwen-flash"


def test_official_source_profile_rejects_low_constraint_chunks(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    trusted_document = _document("DOC_TRUSTED", "official_doc")
    weak_document = _document(
        "DOC_WEAK",
        "official_doc",
        source_constraint_score=0.2,
    )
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

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.HYBRID_OFFICIAL_SOURCE),
    ).retrieve(
        query="official protocol benchmark evidence claim",
        run_id="run-official-reject",
        task_id="T_OFFICIAL_REJECT",
        limit=5,
    )
    persisted_scores = store.get_chunk_scores_for_run("run-official-reject")

    assert [match.chunk.chunk_id for match in matches] == ["CHUNK_TRUSTED"]
    assert [score.chunk_id for score in persisted_scores] == ["CHUNK_TRUSTED"]
    assert all(match.source_constraint_score >= 0.5 for match in matches)


def test_fts_only_profile_uses_bm25_rank_score_without_hybrid_rationale(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document("DOC_FTS", "web")
    chunk = _chunk(
        "CHUNK_FTS",
        document.document_id,
        "RAG retrieval metrics include recall precision map mrr and ndcg.",
    )
    store.write_document(document)
    store.write_chunks([chunk])

    match = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.FTS_ONLY),
    ).retrieve(
        query="rag retrieval metrics recall",
        run_id="run-fts",
        task_id="T_FTS",
        event_id="EVT_FTS_ONLY",
        limit=1,
    )[0]
    persisted = store.get_chunk_scores_for_run("run-fts")[0]
    trace = store.export_rag_trace("run-fts")

    assert match.final_score == match.bm25_score
    assert match.rationale == "FTS/BM25 rank-only retrieval."
    assert persisted.ranking_profile == RetrievalRankingProfile.FTS_ONLY.value
    assert persisted.score_components["bm25_norm"] == persisted.final_score
    assert persisted.embedding_provider is None
    assert persisted.embedding_is_mock is None
    assert persisted.score_components["embedding_mode"] == "skipped_fts_only"
    assert store.get_chunk_embeddings(
        ["CHUNK_FTS"],
        "mock",
        "deterministic-mock-64",
    ) == {}
    assert trace["counts"]["retrieval_events"] == 1
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]
    assert retrieval_trace["ranking_profile"] == RetrievalRankingProfile.FTS_ONLY.value
    assert retrieval_trace["embedding"]["mode"] == "skipped_fts_only"
    assert retrieval_trace["dense"]["pool_candidates"] == 0


def test_beir_bm25_strong_profile_keeps_sparse_signal_dominant(tmp_path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    strong_document = _document("DOC_STRONG_BM25", "peer_reviewed_journal")
    dense_document = _document("DOC_DENSE_NOISE", "peer_reviewed_journal")
    strong_chunk = _chunk(
        "CHUNK_STRONG_BM25",
        strong_document.document_id,
        "scifact randomized trial mortality aspirin endpoint evidence",
    )
    dense_chunk = _chunk(
        "CHUNK_DENSE_NOISE",
        dense_document.document_id,
        "semantically similar background discussion without the exact benchmark terms",
    )
    store.write_document(strong_document)
    store.write_document(dense_document)
    store.write_chunks([strong_chunk, dense_chunk])

    async def fake_embed_query_and_chunks_with_cache(self, *, query, chunks):
        query_embedding = [1.0, 0.0]
        chunk_embeddings = []
        for chunk in chunks:
            if "semantically similar background" in chunk.text:
                chunk_embeddings.append([1.0, 0.0])
            else:
                chunk_embeddings.append([0.0, 1.0])
        return (
            query_embedding,
            chunk_embeddings,
            {
                "embedding_mode": "unit",
                "embedding_provider": "unit",
                "embedding_model": "unit-2d",
                "embedding_dimension": 2,
                "embedding_fallback_used": False,
                "embedding_error": None,
                "embedding_cache_hits": 0,
                "embedding_cache_misses": len(chunks),
            },
        )

    monkeypatch.setattr(
        HybridChunkRetriever,
        "_embed_query_and_chunks_with_cache",
        fake_embed_query_and_chunks_with_cache,
    )

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.BEIR_BM25_STRONG),
    ).retrieve(
        query="scifact randomized trial mortality aspirin endpoint",
        run_id="run-beir-bm25-strong",
        task_id="T_BEIR_BM25_STRONG",
        event_id="EVT_BEIR_BM25_STRONG",
        limit=2,
    )
    persisted = store.get_chunk_scores_for_run("run-beir-bm25-strong")
    trace = store.export_rag_trace("run-beir-bm25-strong")

    assert [match.chunk.chunk_id for match in matches] == [
        "CHUNK_STRONG_BM25",
        "CHUNK_DENSE_NOISE",
    ]
    assert matches[0].bm25_score > matches[1].bm25_score
    assert matches[1].embedding_score > matches[0].embedding_score
    assert "BEIR/SciFact BM25-strong profile" in matches[0].rationale
    assert persisted[0].ranking_profile == RetrievalRankingProfile.BEIR_BM25_STRONG.value
    assert persisted[0].score_components["embedding_mode"] == "unit"
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]
    assert retrieval_trace["ranking_profile"] == RetrievalRankingProfile.BEIR_BM25_STRONG.value
    assert retrieval_trace["dense"]["pool_candidates"] == 2


def test_beir_title_entity_boost_profile_skips_dense_and_records_title_signal(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document(
        "DOC_ADAR",
        "peer_reviewed_journal",
        title="ADAR1 Forms a Complex with Dicer to Promote MicroRNA Processing",
    )
    chunk = _chunk(
        "CHUNK_ADAR",
        document.document_id,
        "ADAR1 binds to Dicer to cleave pre-miRNA and support microRNA processing.",
    )
    store.write_document(document)
    store.write_chunks([chunk])

    match = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST),
    ).retrieve(
        query="ADAR1 binds to Dicer to cleave pre-miRNA",
        run_id="run-title-entity",
        task_id="T_TITLE_ENTITY",
        event_id="EVT_TITLE_ENTITY",
        limit=1,
    )[0]
    persisted = store.get_chunk_scores_for_run("run-title-entity")[0]
    trace = store.export_rag_trace("run-title-entity")

    assert match.title_entity_score > 0.20
    assert "title-entity boost profile" in match.rationale
    assert persisted.ranking_profile == RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST.value
    assert persisted.embedding_provider is None
    assert persisted.score_components["embedding_mode"] == "skipped_title_entity_boost"
    assert persisted.score_components["title_entity"] == pytest.approx(
        match.title_entity_score
    )
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]
    assert retrieval_trace["ranking_profile"] == RetrievalRankingProfile.BEIR_TITLE_ENTITY_BOOST.value
    assert retrieval_trace["dense"]["pool_candidates"] == 0


def test_beir_gated_title_entity_boost_only_promotes_near_tie_entity_match(
    tmp_path,
    monkeypatch,
):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    noisy_document = _document(
        "DOC_GATED_NOISE",
        "peer_reviewed_journal",
        title="ADAR1 mediated RNA editing and tumor adaptation",
    )
    gold_document = _document(
        "DOC_GATED_GOLD",
        "peer_reviewed_journal",
        title="ADAR1 Forms a Complex with Dicer to Promote MicroRNA Processing",
    )
    noisy_chunk = _chunk(
        "CHUNK_GATED_NOISE",
        noisy_document.document_id,
        "ADAR1 related biology without the Dicer pre-miRNA cleavage claim.",
    )
    gold_chunk = _chunk(
        "CHUNK_GATED_GOLD",
        gold_document.document_id,
        "ADAR1 binds to Dicer and promotes microRNA processing from pre-miRNA.",
    )
    store.write_document(noisy_document)
    store.write_document(gold_document)
    store.write_chunks([noisy_chunk, gold_chunk])

    monkeypatch.setattr(
        store,
        "search_chunks_fts",
        lambda query, limit=20, source_families=None: [
            {
                "chunk": noisy_chunk,
                "document": noisy_document,
                "bm25_score": -10.0,
            },
            {
                "chunk": gold_chunk,
                "document": gold_document,
                "bm25_score": -9.6,
            },
        ],
    )

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST),
    ).retrieve(
        query="ADAR1 binds to Dicer to cleave pre-miRNA",
        run_id="run-gated-title-entity",
        task_id="T_GATED_TITLE_ENTITY",
        event_id="EVT_GATED_TITLE_ENTITY",
        limit=2,
    )
    persisted = store.get_chunk_scores_for_run("run-gated-title-entity")
    trace = store.export_rag_trace("run-gated-title-entity")

    assert [match.chunk.chunk_id for match in matches] == [
        "CHUNK_GATED_GOLD",
        "CHUNK_GATED_NOISE",
    ]
    assert matches[0].title_entity_gate_pass is True
    assert matches[0].bm25_gap_ratio_to_previous == pytest.approx(0.04)
    assert "strong_entity" in matches[0].title_entity_gate_reasons
    assert persisted[0].ranking_profile == (
        RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST.value
    )
    assert persisted[0].score_components["title_entity_gate_pass"] is True
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]
    assert retrieval_trace["ranking_profile"] == (
        RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST.value
    )
    assert retrieval_trace["dense"]["pool_candidates"] == 0


def test_beir_gated_title_entity_boost_does_not_fire_without_near_tie(
    tmp_path,
    monkeypatch,
):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    noisy_document = _document(
        "DOC_GATED_FAR_NOISE",
        "peer_reviewed_journal",
        title="ADAR1 mediated RNA editing and tumor adaptation",
    )
    gold_document = _document(
        "DOC_GATED_FAR_GOLD",
        "peer_reviewed_journal",
        title="ADAR1 Forms a Complex with Dicer to Promote MicroRNA Processing",
    )
    noisy_chunk = _chunk(
        "CHUNK_GATED_FAR_NOISE",
        noisy_document.document_id,
        "ADAR1 related biology without the Dicer pre-miRNA cleavage claim.",
    )
    gold_chunk = _chunk(
        "CHUNK_GATED_FAR_GOLD",
        gold_document.document_id,
        "ADAR1 binds to Dicer and promotes microRNA processing from pre-miRNA.",
    )
    store.write_document(noisy_document)
    store.write_document(gold_document)
    store.write_chunks([noisy_chunk, gold_chunk])

    monkeypatch.setattr(
        store,
        "search_chunks_fts",
        lambda query, limit=20, source_families=None: [
            {
                "chunk": noisy_chunk,
                "document": noisy_document,
                "bm25_score": -10.0,
            },
            {
                "chunk": gold_chunk,
                "document": gold_document,
                "bm25_score": -8.0,
            },
        ],
    )

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.BEIR_GATED_TITLE_ENTITY_BOOST),
    ).retrieve(
        query="ADAR1 binds to Dicer to cleave pre-miRNA",
        run_id="run-gated-title-entity-far",
        task_id="T_GATED_TITLE_ENTITY_FAR",
        limit=2,
    )

    assert [match.chunk.chunk_id for match in matches] == [
        "CHUNK_GATED_FAR_NOISE",
        "CHUNK_GATED_FAR_GOLD",
    ]
    assert matches[1].title_entity_gate_pass is False
    assert matches[1].bm25_gap_ratio_to_previous == pytest.approx(0.2)


def test_dense_only_and_rrf_profiles_expose_dense_and_fused_rankings(tmp_path, monkeypatch):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    strong_document = _document("DOC_RRF_BM25", "peer_reviewed_journal")
    dense_document = _document("DOC_RRF_DENSE", "peer_reviewed_journal")
    strong_chunk = _chunk(
        "CHUNK_RRF_BM25",
        strong_document.document_id,
        "scifact exact biomarker endpoint randomized evidence",
    )
    dense_chunk = _chunk(
        "CHUNK_RRF_DENSE",
        dense_document.document_id,
        "semantic paraphrase background without the exact retrieval terms",
    )
    store.write_document(strong_document)
    store.write_document(dense_document)
    store.write_chunks([strong_chunk, dense_chunk])

    async def fake_embed_query_and_chunks_with_cache(self, *, query, chunks):
        query_embedding = [1.0, 0.0]
        chunk_embeddings = []
        for chunk in chunks:
            if "semantic paraphrase background" in chunk.text:
                chunk_embeddings.append([1.0, 0.0])
            else:
                chunk_embeddings.append([0.0, 1.0])
        return (
            query_embedding,
            chunk_embeddings,
            {
                "embedding_mode": "unit",
                "embedding_provider": "unit",
                "embedding_model": "unit-2d",
                "embedding_dimension": 2,
                "embedding_fallback_used": False,
                "embedding_error": None,
                "embedding_cache_hits": 0,
                "embedding_cache_misses": len(chunks),
            },
        )

    monkeypatch.setattr(
        HybridChunkRetriever,
        "_embed_query_and_chunks_with_cache",
        fake_embed_query_and_chunks_with_cache,
    )

    dense_matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.DENSE_ONLY),
    ).retrieve(
        query="scifact exact biomarker endpoint randomized",
        run_id="run-dense-only-profile",
        task_id="T_DENSE_ONLY_PROFILE",
        limit=2,
    )
    rrf_matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.HYBRID_RRF_BM25_BOOST),
    ).retrieve(
        query="scifact exact biomarker endpoint randomized",
        run_id="run-rrf-bm25-boost",
        task_id="T_RRF_BM25_BOOST",
        limit=2,
    )
    persisted = store.get_chunk_scores_for_run("run-rrf-bm25-boost")

    assert [match.chunk.chunk_id for match in dense_matches] == [
        "CHUNK_RRF_DENSE",
        "CHUNK_RRF_BM25",
    ]
    assert [match.chunk.chunk_id for match in rrf_matches] == [
        "CHUNK_RRF_BM25",
        "CHUNK_RRF_DENSE",
    ]
    assert "BM25-boosted reciprocal rank fusion" in rrf_matches[0].rationale
    assert persisted[0].score_components["bm25_rrf"] > persisted[0].score_components["embedding_rrf"]


def test_chunk_retriever_records_source_filter_reasons_in_event_trace(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document(
        "DOC_FILTERED",
        "web",
        citation_safe=False,
        source_quality_tier="low",
        language="zh",
    )
    chunk = _chunk(
        "CHUNK_FILTERED",
        document.document_id,
        "RAG citation safe source requirement evidence should be filtered.",
    )
    store.write_document(document)
    store.write_chunks([chunk])

    matches = HybridChunkRetriever(
        store=store,
        configurable=_config(RetrievalRankingProfile.FTS_ONLY),
    ).retrieve(
        query="rag citation safe source requirement evidence",
        run_id="run-filtered",
        task_id="T_FILTERED",
        event_id="EVT_FILTERED",
        source_requirement=SourceRequirement(
            citation_safe_only=True,
            min_source_quality=0.8,
            allowed_languages=["en"],
        ),
        limit=1,
    )
    trace = store.export_rag_trace("run-filtered")
    retrieval_trace = trace["retrieval_events"][0]["metadata"]["retrieval_trace"]

    assert matches == []
    assert trace["retrieval_events"][0]["failure_reason"] == "no_merged_candidates"
    assert retrieval_trace["fts"]["raw_candidates"] == 1
    assert retrieval_trace["fts"]["eligible_candidates"] == 0
    assert retrieval_trace["fts"]["rejected_candidates"] == 1
    assert retrieval_trace["fts"]["filter_reasons"] == {
        "citation_safe_required": 1,
        "source_quality_too_low": 1,
        "language_not_allowed": 1,
    }
    assert retrieval_trace["fts"]["rejected_examples"][0]["chunk_id"] == "CHUNK_FILTERED"
