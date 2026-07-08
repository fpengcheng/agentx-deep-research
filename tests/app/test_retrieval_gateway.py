"""Research run retrieval gateway tests."""

from __future__ import annotations

import json

import pytest

from open_deep_research.evidence.schema import RetrievalResult, SearchResult
from open_deep_research.retrieval import broker
from open_deep_research_app.research_control.domain.models import (
    SourcePolicySnapshot,
)
from open_deep_research_app.research_runs.infrastructure.retrieval_gateway import (
    SnapshotHybridRetrievalGateway,
)


class FakeProviderRouter:
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def retrieve(self, *, task_id: str, query: str) -> RetrievalResult:
        self.calls.append({
            "task_id": task_id,
            "query": query,
            "provider_chain": self.kwargs.get("provider_chain"),
        })
        return RetrievalResult(
            task_id=task_id,
            query=query,
            provider="serper",
            retrieval_status="success",
            fallback_used=False,
            source_count=1,
            effective_source_count=1,
            results=[
                SearchResult(
                    title="Result",
                    url="https://example.com/result",
                    snippet="Provider chain result",
                    provider="serper",
                    score=0.9,
                )
            ],
            provider_attempts=[
                {
                    "provider": "serper",
                    "status": "success",
                    "result_count": 1,
                }
            ],
        )


@pytest.mark.asyncio
async def test_web_for_gaps_uses_agentx_provider_chain(monkeypatch, tmp_path):
    FakeProviderRouter.calls = []
    monkeypatch.setattr(broker, "ProviderRouter", FakeProviderRouter)

    gateway = SnapshotHybridRetrievalGateway(
        workspace_id="w1",
        evidence_store=None,
        allow_external_search=True,
        source_mode="web_for_gaps",
        trace_dir=str(tmp_path),
    )

    results = await gateway.retrieve(
        run_id="r1",
        attempt_id="a1",
        task_id="T1",
        query="latest policy evidence",
        coverage_ids=["C1"],
        preferred_source_families=["web"],
        allowed_document_ids=[],
        allow_external_search=True,
    )
    gateway.flush_trace_artifacts(run_id="r1", attempt_id="a1")

    assert FakeProviderRouter.calls == [
        {
            "task_id": "T1",
            "query": "latest policy evidence",
            "provider_chain": ["serper", "tavily", "duckduckgo"],
        }
    ]
    assert results[0]["provider"] == "serper"
    assert results[0]["origin"] == "external_search"

    retrieval_trace = json.loads((tmp_path / "retrieval_trace.json").read_text())
    source_trace = json.loads((tmp_path / "source_routing_trace.json").read_text())
    broker_trace = json.loads((tmp_path / "retrieval_broker_trace.json").read_text())
    health_trace = json.loads((tmp_path / "provider_health_trace.json").read_text())

    assert retrieval_trace["calls"][0]["external_invoked"] is True
    assert broker_trace["broker_traces"][0]["task_id"] == "T1"
    assert broker_trace["broker_traces"][0]["actual_source_families"]
    assert source_trace["routes"][0]["external_strategy"] == (
        "only_when_workspace_results_below_threshold"
    )
    assert health_trace["providers"][0]["provider"] == "serper"


@pytest.mark.asyncio
async def test_source_policy_constrains_external_broker_families(monkeypatch, tmp_path):
    FakeProviderRouter.calls = []
    monkeypatch.setattr(broker, "ProviderRouter", FakeProviderRouter)

    gateway = SnapshotHybridRetrievalGateway(
        workspace_id="w1",
        evidence_store=None,
        allow_external_search=True,
        source_mode="external_allowed",
        trace_dir=str(tmp_path),
        source_policy=SourcePolicySnapshot(
            retrieval_mode="external_allowed",
            preferred_source_families=["web"],
            allowed_source_families=["official_doc"],
            excluded_source_families=["web"],
        ),
    )

    await gateway.retrieve(
        run_id="r1",
        attempt_id="a1",
        task_id="T_POLICY",
        query="official source policy evidence",
        coverage_ids=["C1"],
        preferred_source_families=["web"],
        allowed_document_ids=[],
        allow_external_search=True,
    )
    gateway.flush_trace_artifacts(run_id="r1", attempt_id="a1")

    broker_trace = json.loads((tmp_path / "retrieval_broker_trace.json").read_text())
    source_trace = json.loads((tmp_path / "source_routing_trace.json").read_text())

    assert broker_trace["broker_traces"][0]["preferred_source_families"] == [
        "official_doc"
    ]
    assert broker_trace["broker_traces"][0]["actual_source_families"] == [
        "official_doc"
    ]
    assert source_trace["routes"][0]["source_policy"]["allowed_source_families"] == [
        "official_doc"
    ]
    assert source_trace["routes"][0]["source_policy"]["excluded_source_families"] == [
        "web"
    ]


@pytest.mark.asyncio
async def test_workspace_only_disables_provider_chain(monkeypatch):
    FakeProviderRouter.calls = []
    monkeypatch.setattr(broker, "ProviderRouter", FakeProviderRouter)

    gateway = SnapshotHybridRetrievalGateway(
        workspace_id="w1",
        evidence_store=None,
        allow_external_search=True,
        source_mode="workspace_only",
    )

    results = await gateway.retrieve(
        run_id="r1",
        attempt_id="a1",
        task_id="T1",
        query="workspace evidence",
        coverage_ids=[],
        preferred_source_families=[],
        allowed_document_ids=[],
        allow_external_search=True,
    )

    assert results == []
    assert FakeProviderRouter.calls == []
