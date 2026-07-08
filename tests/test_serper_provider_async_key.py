import pytest

from open_deep_research.evidence.search_provider import SerperSearchProvider


@pytest.mark.asyncio
async def test_serper_search_provider_awaits_async_key_helper(monkeypatch):
    observed = {"awaited": False, "api_key": None}

    async def fake_get_serper_api_key(config):
        observed["awaited"] = True
        return "serper-test-key"

    class FakeUnifiedProvider:
        def __init__(self, *, api_key):
            observed["api_key"] = api_key

        async def search(self, request):
            class _Item:
                title = "Example"
                url = "https://example.com"
                snippet = "snippet"
                score = 0.5
                raw = {}

            return [_Item()]

    monkeypatch.setattr(
        "open_deep_research.evidence.search_provider.get_serper_api_key",
        fake_get_serper_api_key,
    )
    monkeypatch.setattr(
        "open_deep_research.search.providers.serper.SerperSearchProvider",
        FakeUnifiedProvider,
    )

    provider = SerperSearchProvider(config={"configurable": {}})
    results = await provider.search("test query", max_results=1)

    assert observed["awaited"] is True
    assert observed["api_key"] == "serper-test-key"
    assert results[0].url == "https://example.com"
