"""Embedding providers and fallback helpers for evidence compression."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from openai import AsyncOpenAI

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.embedding import mock_embed_texts


class BaseEmbeddingProvider(ABC):
    """Abstract embedding provider interface."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts."""

    async def embed_query(self, query: str) -> list[float]:
        """Embed a single query using the batch interface."""

        return (await self.embed_texts([query]))[0]

    async def aclose(self) -> None:
        """Release provider resources when the provider owns async clients."""
        return None


class MockEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic mock provider used in tests and fallback flows."""

    def __init__(self, dim: int = 64) -> None:
        self.provider_name = "mock"
        self.model_name = f"deterministic-mock-{dim}"
        self.dim = dim

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return mock_embed_texts(texts, dimensions=self.dim)


class OpenAICompatibleEmbeddingProvider(BaseEmbeddingProvider):
    """OpenAI-compatible provider for DashScope/OpenAI embedding endpoints."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str | None = None,
        timeout: int = 30,
        batch_size: int = 10,
    ) -> None:
        self.provider_name = "openai_compatible"
        self.model_name = model
        self.batch_size = batch_size
        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for index in range(0, len(texts), self.batch_size):
            batch = texts[index : index + self.batch_size]
            response = await self.client.embeddings.create(
                model=self.model_name,
                input=batch,
            )
            vectors.extend([list(item.embedding) for item in response.data])
        return vectors

    async def aclose(self) -> None:
        await self.client.close()


def create_embedding_provider(config: Configuration) -> BaseEmbeddingProvider:
    """Create the configured primary embedding provider."""

    provider = config.embedding_provider
    if provider == "mock":
        return MockEmbeddingProvider()
    if provider == "openai_compatible":
        api_key = config.embedding_api_key
        if not api_key:
            raise ValueError("Missing embedding API key for openai_compatible provider")
        return OpenAICompatibleEmbeddingProvider(
            api_key=api_key,
            model=config.embedding_model,
            base_url=config.embedding_base_url,
            timeout=config.embedding_timeout,
            batch_size=config.embedding_batch_size,
        )
    raise ValueError(f"Unknown embedding provider: {provider}")


def create_fallback_embedding_provider(config: Configuration) -> BaseEmbeddingProvider:
    """Create the configured fallback embedding provider."""

    provider = config.embedding_fallback_provider
    if provider == "mock":
        return MockEmbeddingProvider()
    if provider == "openai_compatible":
        api_key = config.embedding_api_key
        if not api_key:
            raise ValueError("Missing embedding API key for fallback embedding provider")
        return OpenAICompatibleEmbeddingProvider(
            api_key=api_key,
            model=config.embedding_model,
            base_url=config.embedding_base_url,
            timeout=config.embedding_timeout,
            batch_size=config.embedding_batch_size,
        )
    raise ValueError(f"Unknown fallback embedding provider: {provider}")


async def embed_with_fallback(
    *,
    texts: list[str],
    primary_provider: BaseEmbeddingProvider,
    fallback_provider: BaseEmbeddingProvider,
) -> tuple[list[list[float]], dict[str, Any]]:
    """Embed texts with a primary provider and fallback metadata."""

    try:
        vectors = await primary_provider.embed_texts(texts)
        return vectors, {
            "embedding_mode": "real" if primary_provider.provider_name != "mock" else "mock",
            "embedding_provider": primary_provider.provider_name,
            "embedding_model": primary_provider.model_name,
            "embedding_dimension": len(vectors[0]) if vectors else 0,
            "embedding_fallback_used": False,
            "embedding_error": None,
        }
    except Exception as exc:
        vectors = await fallback_provider.embed_texts(texts)
        return vectors, {
            "embedding_mode": "fallback",
            "embedding_provider": fallback_provider.provider_name,
            "embedding_model": fallback_provider.model_name,
            "embedding_dimension": len(vectors[0]) if vectors else 0,
            "embedding_fallback_used": True,
            "embedding_error": str(exc),
        }
    finally:
        await primary_provider.aclose()
        if fallback_provider is not primary_provider:
            await fallback_provider.aclose()
