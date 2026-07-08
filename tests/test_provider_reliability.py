import asyncio

import pytest

from open_deep_research.evidence.provider_router import ProviderRouter
from open_deep_research.evidence.schema import SearchResult


class FlakyProvider:
    name = "flaky"

    def __init__(self):
        self.calls = 0

    async def search(self, query: str, max_results: int = 5):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("temporary outage")
        return [
            SearchResult(
                title="Recovered result",
                url="https://example.com/recovered",
                snippet=f"Recovered evidence for {query}",
                provider=self.name,
            )
        ][:max_results]


class SlowProvider:
    name = "slow"

    async def search(self, query: str, max_results: int = 5):
        del query, max_results
        await asyncio.sleep(0.2)
        return []


class CapturingProvider:
    name = "capturing"

    def __init__(self):
        self.queries: list[str] = []

    async def search(self, query: str, max_results: int = 5):
        self.queries.append(query)
        return [
            SearchResult(
                title="Captured query result",
                url="https://example.com/captured",
                snippet="Captured query evidence",
                provider=self.name,
            )
        ][:max_results]


@pytest.mark.asyncio
async def test_provider_router_retries_same_provider_before_fallback(monkeypatch):
    flaky_provider = FlakyProvider()

    def fake_make_search_provider(name, *, config=None):
        del config
        if name == "flaky":
            return flaky_provider
        raise AssertionError("fallback should not be needed after retry succeeds")

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        fake_make_search_provider,
    )
    router = ProviderRouter(
        primary_provider="flaky",
        fallback_providers=["unused"],
        min_effective_sources=1,
        retry_attempts=2,
        timeout_seconds=1,
    )

    result = await router.retrieve(task_id="T1", query="provider retry test")

    assert result.retrieval_status == "success"
    assert result.provider == "flaky"
    assert result.fallback_used is False
    assert flaky_provider.calls == 2
    assert "temporary outage" in result.search_errors[0]
    assert "attempt 1/2" in result.search_errors[0]
    assert result.provider_attempts[0]["provider"] == "flaky"
    assert result.provider_attempts[0]["status"] == "success"
    assert [attempt["status"] for attempt in result.provider_attempts[0]["attempts"]] == [
        "error",
        "success",
    ]


@pytest.mark.asyncio
async def test_provider_router_times_out_and_falls_back(monkeypatch):
    def fake_make_search_provider(name, *, config=None):
        del config
        if name == "slow":
            return SlowProvider()
        if name == "local_mock":
            from open_deep_research.evidence.search_provider import LocalMockSearchProvider

            return LocalMockSearchProvider()
        raise AssertionError(f"unexpected provider: {name}")

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        fake_make_search_provider,
    )
    router = ProviderRouter(
        primary_provider="slow",
        fallback_providers=["local_mock"],
        min_effective_sources=2,
        retry_attempts=1,
        timeout_seconds=1,
    )
    router.timeout_seconds = 0.01

    result = await router.retrieve(task_id="T1", query="provider timeout test")

    assert result.retrieval_status == "success"
    assert result.provider == "local_mock"
    assert result.fallback_used is True
    assert any("timeout after" in error for error in result.search_errors)
    assert [attempt["provider"] for attempt in result.provider_attempts] == [
        "slow",
        "local_mock",
    ]
    assert result.provider_attempts[0]["status"] == "failed"
    assert result.provider_attempts[0]["attempts"][0]["status"] == "timeout"
    assert result.provider_attempts[1]["fallback_provider"] is True
    assert result.provider_attempts[1]["status"] == "success"


@pytest.mark.asyncio
async def test_provider_router_truncates_provider_query(monkeypatch):
    capturing_provider = CapturingProvider()

    def fake_make_search_provider(name, *, config=None):
        del config
        if name == "capturing":
            return capturing_provider
        raise AssertionError(f"unexpected provider: {name}")

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.make_search_provider",
        fake_make_search_provider,
    )
    router = ProviderRouter(
        primary_provider="capturing",
        fallback_providers=[],
        min_effective_sources=1,
        retry_attempts=1,
        timeout_seconds=1,
    )
    long_query = " ".join(["material composition optimization"] * 40)

    result = await router.retrieve(task_id="T_LONG", query=long_query)

    assert result.retrieval_status == "success"
    assert result.query == long_query
    assert result.query_was_truncated is True
    assert result.provider_query == capturing_provider.queries[0]
    assert len(capturing_provider.queries[0]) <= 380
    assert not capturing_provider.queries[0].endswith(" ")
