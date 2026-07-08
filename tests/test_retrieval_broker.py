import pytest
from langchain_core.messages import AIMessage

from open_deep_research.configuration import Configuration
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.deep_researcher import _run_dag_research_task
from open_deep_research.retrieval import (
    RetrievalBroker,
    RetrievalRequest,
    SourceFamily,
    choose_source_families,
)


def test_choose_source_families_uses_preference_then_policy():
    families = choose_source_families(
        task_type="literature_review",
        preferred_source_families=["memory", "academic", "memory"],
    )

    assert families[:3] == ["memory", "academic", "web"]


@pytest.mark.asyncio
async def test_retrieval_broker_uses_mcp_source_family(monkeypatch):
    class FakeMCPTool:
        name = "research_docs"

        async def ainvoke(self, payload):
            return {"answer": f"MCP evidence for {payload['query']}"}

    async def fake_load_mcp_tools(config, existing_tool_names):
        del config, existing_tool_names
        return [FakeMCPTool()]

    monkeypatch.setattr(
        "open_deep_research.retrieval.providers.mcp_provider.load_mcp_tools",
        fake_load_mcp_tools,
    )
    configurable = Configuration(
        search_provider_chain=["local_mock"],
        retrieval_source_families=["mcp"],
        min_effective_sources=1,
    )
    broker = RetrievalBroker(configurable=configurable, config={"configurable": {}})

    result = await broker.retrieve(
        RetrievalRequest(
            run_id="test_run",
            task_id="T_MCP",
            coverage_ids=["COV_MCP"],
            task_type="official_doc_analysis",
            query="A2A MCP protocol comparison",
            preferred_source_families=[SourceFamily.MCP.value],
            max_results_per_family=2,
            require_external_sources=True,
            allow_memory_recall=True,
        )
    )

    assert result.retrieval.retrieval_status == "success"
    assert result.retrieval.provider == "mcp"
    assert result.trace.actual_source_families == ["mcp"]
    assert result.trace.provider_by_family["mcp"] == "mcp"
    assert result.retrieval.results[0].url.startswith("mcp://research_docs/")


@pytest.mark.asyncio
async def test_retrieval_broker_falls_back_from_mcp_to_web(monkeypatch):
    async def fake_load_mcp_tools(config, existing_tool_names):
        del config, existing_tool_names
        return []

    monkeypatch.setattr(
        "open_deep_research.retrieval.providers.mcp_provider.load_mcp_tools",
        fake_load_mcp_tools,
    )
    configurable = Configuration(
        search_provider_chain=["local_mock"],
        search_provider_fallbacks=[],
        retrieval_source_families=["mcp", "web"],
        min_effective_sources=2,
    )
    broker = RetrievalBroker(configurable=configurable, config={"configurable": {}})

    result = await broker.retrieve(
        RetrievalRequest(
            run_id="test_run",
            task_id="T_MCP_FALLBACK",
            coverage_ids=["COV_MCP"],
            task_type="official_doc_analysis",
            query="A2A MCP protocol comparison",
            preferred_source_families=[SourceFamily.MCP.value],
            max_results_per_family=3,
            require_external_sources=True,
            allow_memory_recall=True,
        )
    )

    assert result.retrieval.retrieval_status == "success"
    assert result.retrieval.provider == "local_mock"
    assert result.trace.actual_source_families == ["mcp", "web"]
    assert result.trace.fallbacks[0]["source_family"] == "mcp"
    assert result.trace.results_by_family["mcp"] == 0
    assert result.trace.results_by_family["web"] == 3
    assert result.trace.provider_attempts_by_family["web"][0]["provider"] == "local_mock"
    assert result.trace.provider_attempts_by_family["web"][0]["status"] == "success"


@pytest.mark.asyncio
async def test_retrieval_broker_respects_source_family_allow_list():
    configurable = Configuration(
        search_provider_chain=["local_mock"],
        search_provider_fallbacks=[],
        retrieval_source_families=["web"],
        min_effective_sources=2,
    )
    broker = RetrievalBroker(configurable=configurable, config={"configurable": {}})

    result = await broker.retrieve(
        RetrievalRequest(
            run_id="test_run",
            task_id="T1",
            coverage_ids=["COV_001"],
            task_type="literature_review",
            query="AI labor market literature",
            preferred_source_families=["academic", "memory"],
            max_results_per_family=3,
            require_external_sources=True,
            allow_memory_recall=True,
        )
    )

    assert result.trace.preferred_source_families == ["web"]
    assert result.trace.actual_source_families == ["web"]
    assert result.trace.fallbacks == []


@pytest.mark.asyncio
async def test_retrieval_broker_routes_academic_through_provider_chain():
    configurable = Configuration(
        search_provider_chain=["local_mock"],
        search_provider_fallbacks=[],
        min_effective_sources=2,
    )
    broker = RetrievalBroker(configurable=configurable, config={"configurable": {}})

    result = await broker.retrieve(
        RetrievalRequest(
            run_id="test_run",
            task_id="T1",
            coverage_ids=["COV_001"],
            task_type="literature_review",
            query="AI coding agents risks",
            preferred_source_families=[SourceFamily.ACADEMIC.value],
            max_results_per_family=3,
            require_external_sources=True,
            allow_memory_recall=True,
        )
    )

    assert result.retrieval.retrieval_status == "success"
    assert result.retrieval.provider == "local_mock"
    assert result.trace.actual_source_families == ["academic"]
    assert result.trace.fallbacks == []
    assert result.trace.results_by_family["academic"] == 3
    assert result.trace.provider_attempts_by_family["academic"][0]["provider"] == "local_mock"


@pytest.mark.asyncio
async def test_retrieval_broker_routes_official_doc_through_provider_chain():
    configurable = Configuration(
        search_provider_chain=["local_mock"],
        search_provider_fallbacks=[],
        min_effective_sources=2,
    )
    broker = RetrievalBroker(configurable=configurable, config={"configurable": {}})

    result = await broker.retrieve(
        RetrievalRequest(
            run_id="test_run",
            task_id="T_OFFICIAL",
            coverage_ids=["COV_OFFICIAL"],
            task_type="official_doc_analysis",
            query="Google A2A protocol official documentation",
            preferred_source_families=[SourceFamily.OFFICIAL_DOC.value],
            max_results_per_family=3,
            require_external_sources=True,
            allow_memory_recall=True,
        )
    )

    assert result.retrieval.retrieval_status == "success"
    assert result.retrieval.provider == "local_mock"
    assert result.trace.actual_source_families == ["official_doc"]
    assert result.trace.fallbacks == []
    assert result.trace.results_by_family["official_doc"] == 3
    assert result.trace.provider_attempts_by_family["official_doc"][0]["provider"] == "local_mock"


@pytest.mark.asyncio
async def test_dag_research_task_uses_retrieval_broker_trace(tmp_path, monkeypatch):
    class DummySynthesisModel:
        async def ainvoke(self, messages):
            del messages
            return AIMessage(content="- Broker routed evidence successfully.")

    monkeypatch.setattr(
        "open_deep_research.deep_researcher.build_chat_model",
        lambda *_args, **_kwargs: DummySynthesisModel(),
    )

    task = ResearchTask(
        task_id="T1",
        title="Literature style task",
        task_type="literature_review",
        objective="Find evidence about AI coding agents.",
        query="AI coding agents risks",
        coverage_ids=["COV_001"],
        preferred_source_families=["academic"],
    )
    output = await _run_dag_research_task(
        task,
        parent_outputs={},
        config={
            "configurable": {
                "thread_id": "broker-runtime-test",
                "enable_retrieval_broker": True,
                "search_provider_chain": ["local_mock"],
                "min_effective_sources": 2,
                "max_results_per_source_family": 3,
                "evidence_store_path": str(tmp_path / "evidence.db"),
                "embedding_provider": "mock",
                "embedding_model": "mock",
                "embedding_fallback_provider": "mock",
                "research_model": "openai:gpt-4.1",
                "research_model_max_tokens": 1000,
            }
        },
    )

    trace = output.metadata["retrieval_broker_trace"]
    assert trace["preferred_source_families"][:2] == ["academic", "web"]
    assert trace["actual_source_families"] == ["academic"]
    assert trace["fallbacks"] == []
    assert output.coverage_ids == ["COV_001"]
