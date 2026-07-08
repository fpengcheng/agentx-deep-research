import os

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.embeddings import (
    BaseEmbeddingProvider,
    MockEmbeddingProvider,
    create_embedding_provider,
    embed_with_fallback,
)


@pytest.mark.asyncio
async def test_mock_embedding_provider_returns_vectors():
    provider = MockEmbeddingProvider(dim=32)
    vectors = await provider.embed_texts(["alpha", "beta"])

    assert len(vectors) == 2
    assert len(vectors[0]) == 32


def test_create_embedding_provider_mock():
    configuration = Configuration.from_runnable_config(
        {"configurable": {"embedding_provider": "mock"}}
    )

    provider = create_embedding_provider(configuration)

    assert isinstance(provider, MockEmbeddingProvider)


def test_openai_compatible_requires_key(monkeypatch):
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)

    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_model": "text-embedding-v4",
            }
        }
    )

    with pytest.raises(ValueError, match="Missing embedding API key"):
        create_embedding_provider(configuration)


class _FailingProvider(BaseEmbeddingProvider):
    provider_name = "openai_compatible"
    model_name = "text-embedding-v4"

    def __init__(self) -> None:
        self.closed = False

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        del texts
        raise RuntimeError("boom")

    async def aclose(self) -> None:
        self.closed = True


class _TrackingProvider(BaseEmbeddingProvider):
    provider_name = "tracking"
    model_name = "tracking"

    def __init__(self, *, fail: bool = False, dim: int = 8) -> None:
        self.fail = fail
        self.dim = dim
        self.closed = False

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("boom")
        return [[float(index + 1)] * self.dim for index, _text in enumerate(texts)]

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_embed_with_fallback_uses_mock_provider_on_failure():
    primary = _FailingProvider()
    fallback = MockEmbeddingProvider(dim=16)

    vectors, meta = await embed_with_fallback(
        texts=["hello", "world"],
        primary_provider=primary,
        fallback_provider=fallback,
    )

    assert len(vectors) == 2
    assert len(vectors[0]) == 16
    assert meta["embedding_mode"] == "fallback"
    assert meta["embedding_provider"] == "mock"
    assert meta["embedding_fallback_used"] is True
    assert "boom" in meta["embedding_error"]
    assert primary.closed is True


@pytest.mark.asyncio
async def test_embed_with_fallback_closes_primary_and_fallback_providers():
    primary = _TrackingProvider()
    fallback = _TrackingProvider()

    vectors, meta = await embed_with_fallback(
        texts=["hello"],
        primary_provider=primary,
        fallback_provider=fallback,
    )

    assert vectors == [[1.0] * 8]
    assert meta["embedding_fallback_used"] is False
    assert primary.closed is True
    assert fallback.closed is True


@pytest.mark.asyncio
async def test_embed_with_fallback_closes_fallback_after_primary_failure():
    primary = _TrackingProvider(fail=True)
    fallback = _TrackingProvider(dim=4)

    vectors, meta = await embed_with_fallback(
        texts=["hello"],
        primary_provider=primary,
        fallback_provider=fallback,
    )

    assert vectors == [[1.0] * 4]
    assert meta["embedding_fallback_used"] is True
    assert primary.closed is True
    assert fallback.closed is True


@pytest.mark.skipif(
    not os.getenv("EMBEDDING_API_KEY") and not os.getenv("DASHSCOPE_API_KEY"),
    reason="No embedding API key configured",
)
@pytest.mark.asyncio
async def test_openai_compatible_provider_integration_shape():
    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "openai_compatible",
                "embedding_model": os.getenv("EMBEDDING_MODEL", "text-embedding-v4"),
                "embedding_base_url": os.getenv(
                    "EMBEDDING_BASE_URL",
                    "https://dashscope.aliyuncs.com/compatible-mode/v1",
                ),
            }
        }
    )
    provider = create_embedding_provider(configuration)
    try:
        vectors = await provider.embed_texts(["foo", "bar"])
    finally:
        await provider.aclose()

    assert len(vectors) == 2
    assert len(vectors[0]) > 0
