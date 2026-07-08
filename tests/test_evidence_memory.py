from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.dag.result_aggregator import aggregate_dag_results
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.deep_researcher import _run_dag_research_task, final_report_generation
from open_deep_research.evidence import (
    EvidenceStore,
    ProviderRouter,
    compress_evidence,
)
from open_deep_research.evidence.schema import SearchResult


class DummyResearchModel:
    async def ainvoke(self, messages):
        del messages
        return AIMessage(
            content=(
                "Evidence-backed summary.\n"
                "- Teams use coding agents for code review.\n"
                "- Human oversight remains necessary.\n"
            )
        )


class FailingProvider:
    name = "duckduckgo"

    async def search(self, query: str, max_results: int = 5):
        del query, max_results
        raise RuntimeError("rate limited")


class MockFallbackProvider:
    name = "local_mock"

    async def search(self, query: str, max_results: int = 5):
        del max_results
        return [
            SearchResult(
                title="Fallback source",
                url="https://fallback.local/1",
                snippet=f"Fallback evidence for {query}",
                provider=self.name,
                score=0.7,
            ),
            SearchResult(
                title="Fallback source 2",
                url="https://fallback.local/2",
                snippet=f"Additional fallback evidence for {query}",
                provider=self.name,
                score=0.6,
            ),
        ]


class RawFullTextProvider:
    name = "raw_fulltext"

    async def search(self, query: str, max_results: int = 5):
        long_body = (
            f"Traceable RAG evidence for {query}. "
            "Document backed chunks preserve claim support, source metadata, "
            "citation markers, and retrieval metrics for writer selection. "
        ) * 12
        return [
            SearchResult(
                title=f"Raw fulltext source {index}",
                url=f"https://raw.local/doc-{index}",
                snippet=f"Raw source {index} supports traceable RAG evidence.",
                provider=self.name,
                score=0.9 - index * 0.1,
                raw={"raw_content": long_body, "content_type": "text/plain"},
            )
            for index in range(1, max_results + 1)
        ]


class RepairAwareFullTextProvider:
    name = "repair_fulltext"

    def __init__(self):
        self.queries = []

    async def search(self, query: str, max_results: int = 5):
        del max_results
        self.queries.append(query)
        repaired = "additional independent source" in query or "Only 1 independent" in query
        domain = "repair-two.local" if repaired else "repair-one.local"
        index = 2 if repaired else 1
        long_body = (
            f"Independent document {index} supports traceable RAG evidence. "
            "Full text chunks preserve citation binding and claim support metrics. "
        ) * 12
        return [
            SearchResult(
                title=f"Repair source {index}",
                url=f"https://{domain}/doc-{index}",
                snippet=f"Repair source {index} supports traceable RAG evidence.",
                provider=self.name,
                score=0.9,
                raw={"raw_content": long_body, "content_type": "text/plain"},
            )
        ]


def build_task_config(tmp_path: Path, **overrides) -> dict:
    configurable = {
        "search_provider_chain": ["local_mock"],
        "max_search_results": 5,
        "min_effective_sources": 2,
        "evidence_store_path": str(tmp_path / "evidence.db"),
        "embedding_provider": "mock",
        "embedding_model": "text-embedding-v4",
        "embedding_fallback_provider": "mock",
        "compression_l1_top_k": 30,
        "compression_l2_top_k": 10,
        "compression_l3_top_k": 5,
        "research_model": "openai:gpt-4.1",
        "research_model_max_tokens": 1000,
        "final_report_model": "openai:gpt-4.1",
        "final_report_model_max_tokens": 1000,
        "dag_trace_dir": str(tmp_path),
    }
    configurable.update(overrides)
    return {"configurable": configurable}


@pytest.mark.asyncio
async def test_local_mock_task_persists_evidence_and_writer_can_trace_ids(tmp_path):
    task = ResearchTask(
        task_id="T1",
        title="Mock research task",
        task_type="research",
        objective="Summarize agent use cases",
        query="AI coding agents use cases",
    )
    config = build_task_config(tmp_path)

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyResearchModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        output = await _run_dag_research_task(task, {}, config)

    assert output.retrieval_status == "success"
    assert output.source_count > 0
    assert output.evidence_ids

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    task_rows = store.search_by_task("T1")
    assert task_rows
    assert all(row["source_url"] for row in task_rows)
    assert all(row["title"] for row in task_rows)
    assert all(row["chunk_text"] for row in task_rows)

    fetched_rows = store.get_by_ids(output.evidence_ids)
    assert [row["id"] for row in fetched_rows] == output.evidence_ids
    assert all(row["selected_stage"] == "writer" for row in fetched_rows)
    assert all(row["selected_for_writer"] == 1 for row in fetched_rows)
    assert all(row["evidence_quality_reason"] for row in fetched_rows)
    selected_evidence = output.metadata["selected_evidence"]
    assert selected_evidence
    assert all(row["selected_stage"] == "writer" for row in selected_evidence)
    assert all(row["selected_for_writer"] == 1 for row in selected_evidence)
    assert store.search_by_query("coding agents")

    task.result = output
    aggregated = aggregate_dag_results([task])
    assert "[E" in aggregated["notes"][0]

    state = {
        "messages": [HumanMessage(content="生成最终报告")],
        "notes": [
            "[DAG_AGGREGATED_CONTEXT_BEGIN]\n"
            + aggregated["final_context"]
            + "\n[DAG_AGGREGATED_CONTEXT_END]"
        ],
        "raw_notes": aggregated["raw_notes"],
        "dag_enabled": True,
        "dag_plan": {"plan_id": "test_plan"},
        "dag_task_outputs": aggregated["task_outputs"],
        "dag_execution_summary": aggregated["execution_summary"],
        "dag_final_context": aggregated["final_context"],
        "retrieval_trace": aggregated["retrieval_trace"],
        "compression_trace": aggregated["compression_trace"],
        "evidence_summary": aggregated["evidence_summary"],
    }

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyResearchModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await final_report_generation(state, config)

    assert "[E" in result["final_report_input_findings"]


@pytest.mark.asyncio
async def test_fulltext_task_uses_chunk_compression_trace(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        lambda *_args, **_kwargs: RawFullTextProvider(),
    )
    monkeypatch.setattr(
        "open_deep_research.retrieval.providers.candidate.make_search_provider",
        lambda *_args, **_kwargs: RawFullTextProvider(),
    )
    task = ResearchTask(
        task_id="T_FULLTEXT",
        title="Fulltext RAG task",
        task_type="research",
        objective="Summarize traceable RAG evidence",
        query="traceable RAG evidence",
    )
    config = build_task_config(
        tmp_path,
        thread_id="run-fulltext-compress",
        rag_profile="dag_fulltext",
        search_provider_chain=["raw_fulltext"],
        enable_fulltext_ingestion=True,
        enable_chunk_level_evidence=True,
        max_documents_to_fetch_per_task=2,
        max_chunks_for_task_writer=2,
        max_chunks_per_document=1,
        max_chunks_per_domain=2,
    )

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyResearchModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        output = await _run_dag_research_task(task, {}, config)

    chunk_trace = output.metadata["chunk_compression_trace"]
    assert chunk_trace is not None
    assert output.metadata["candidate_provider_used"] is True
    assert chunk_trace["selected_chunk_ids"] == output.metadata["used_chunk_ids"]
    assert output.metadata["selected_chunks"] == output.metadata["used_chunk_ids"]
    assert output.metadata["used_chunk_ids"]

    store = EvidenceStore(str(tmp_path / "evidence.db"))
    writer_chunks = store.list_writer_selected_chunks_for_run("run-fulltext-compress")
    assert [pair["chunk"].chunk_id for pair in writer_chunks] == output.metadata["used_chunk_ids"]
    persisted_scores = store.get_chunk_scores_for_run("run-fulltext-compress")
    raw_fulltext_scores = [
        score for score in persisted_scores if score.selected_stage == "raw_fulltext"
    ]
    assert raw_fulltext_scores
    assert raw_fulltext_scores[0].score_components["retrieval_text_present"] is True
    assert raw_fulltext_scores[0].score_components["has_embedding_text"] is True
    assert raw_fulltext_scores[0].score_components["has_fts_text"] is True
    assert raw_fulltext_scores[0].score_components["token_feature_keys"]


@pytest.mark.asyncio
async def test_fulltext_iterative_task_retrieval_repairs_weak_sufficiency(tmp_path, monkeypatch):
    provider = RepairAwareFullTextProvider()
    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        lambda *_args, **_kwargs: provider,
    )
    monkeypatch.setattr(
        "open_deep_research.retrieval.providers.candidate.make_search_provider",
        lambda *_args, **_kwargs: provider,
    )
    task = ResearchTask(
        task_id="T_REPAIR",
        title="Fulltext repair task",
        task_type="research",
        objective="Summarize traceable RAG evidence with independent sources",
        query="traceable RAG repair evidence",
        priority="high",
    )
    config = build_task_config(
        tmp_path,
        thread_id="run-fulltext-repair",
        rag_profile="dag_fulltext",
        search_provider_chain=["repair_fulltext"],
        enable_fulltext_ingestion=True,
        enable_chunk_level_evidence=True,
        enable_iterative_task_retrieval=True,
        enable_evidence_sufficiency_judge=True,
        max_retrieval_rounds=2,
        max_documents_to_fetch_per_task=1,
        max_chunks_for_task_writer=2,
        max_chunks_per_document=1,
        max_chunks_per_domain=1,
        min_independent_documents_for_high_risk=2,
    )

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyResearchModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        output = await _run_dag_research_task(task, {}, config)

    iterative = output.metadata["iterative_task_retrieval"]
    assert iterative["enabled"] is True
    assert iterative["total_rounds"] == 2
    assert iterative["rounds"][0]["sufficiency"]["label"] == "weak"
    assert iterative["rounds"][0]["query_repair"]["should_repair"] is True
    assert output.metadata["sufficiency"]["label"] == "sufficient"
    assert len(set(output.metadata["used_chunk_ids"])) == 2


@pytest.mark.asyncio
async def test_provider_router_uses_fallback_when_primary_fails(monkeypatch):
    def fake_make_search_provider(name: str, *, config=None):
        del config
        if name == "duckduckgo":
            return FailingProvider()
        if name == "local_mock":
            return MockFallbackProvider()
        raise AssertionError(f"unexpected provider {name}")

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        fake_make_search_provider,
    )
    router = ProviderRouter(
        primary_provider="duckduckgo",
        max_results=5,
        min_effective_sources=2,
    )
    result = await router.retrieve(task_id="T1", query="fallback example")

    assert result.fallback_used is True
    assert result.retrieval_status == "success"
    assert result.search_errors
    assert result.source_count == 2


@pytest.mark.asyncio
async def test_failed_retrieval_does_not_look_high_quality(tmp_path, monkeypatch):
    task = ResearchTask(
        task_id="T2",
        title="Failure task",
        task_type="research",
        objective="Handle provider failure",
        query="provider failure case",
    )
    config = build_task_config(
        tmp_path,
        search_provider_chain=["duckduckgo"],
        search_provider_fallbacks=[],
    )

    def fake_make_search_provider(name: str, *, config=None):
        del config
        assert name == "duckduckgo"
        return FailingProvider()

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        fake_make_search_provider,
    )

    with patch(
        "open_deep_research.deep_researcher.build_chat_model",
        return_value=DummyResearchModel(),
    ), patch(
        "open_deep_research.deep_researcher.get_api_key_for_model",
        return_value="test-key",
    ):
        output = await _run_dag_research_task(task, {}, config)

    assert output.retrieval_status == "failed"
    assert output.evidence_quality == "none"
    assert output.metadata["search_errors"]
    assert output.evidence_ids == []


@pytest.mark.asyncio
async def test_compress_evidence_reduces_duplicates():
    evidence_rows = [
        {
            "id": 1,
            "task_id": "T1",
            "query": "agents",
            "chunk_text": "Agents help with code review and testing automation.",
            "summary": "Agents help with code review.",
            "title": "Source A",
            "source_url": "https://example.com/a",
            "evidence_quality": "none",
            "is_external_source": 1,
        },
        {
            "id": 2,
            "task_id": "T1",
            "query": "agents",
            "chunk_text": "Agents help with code review and testing automation.",
            "summary": "Agents help with code review.",
            "title": "Source A duplicate",
            "source_url": "https://example.com/a",
            "evidence_quality": "none",
            "is_external_source": 1,
        },
        {
            "id": 3,
            "task_id": "T1",
            "query": "agents",
            "chunk_text": "Human review is still needed before shipping agent-written code.",
            "summary": "Human review remains important.",
            "title": "Source B",
            "source_url": "https://example.com/b",
            "evidence_quality": "none",
            "is_external_source": 1,
        },
    ]

    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_model": "text-embedding-v4",
                "embedding_fallback_provider": "mock",
            }
        }
    )

    selected, trace = await compress_evidence(
        configurable=configuration,
        task_id="T1",
        query="agents code review",
        retrieval_status="success",
        evidence_rows=evidence_rows,
        l1_top_k=3,
        l2_top_k=2,
        l3_top_k=1,
    )

    assert len(evidence_rows) > len(selected)
    assert trace.raw_chunks == 3
    assert trace.selected_chunks == 1
    assert trace.compression_ratio > 0
    assert trace.embedding_provider == "mock"
    assert trace.embedding_mode == "mock"
    assert trace.selection_updates
    assert selected[0]["selected_stage"] == "writer"
