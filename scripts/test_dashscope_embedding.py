"""Minimal connectivity test for DashScope text-embedding-v4."""

from __future__ import annotations

import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI


async def main() -> None:
    """Request a couple of embeddings and print their shape."""

    load_dotenv(".env")
    api_key = os.getenv("EMBEDDING_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        raise SystemExit("Missing EMBEDDING_API_KEY or DASHSCOPE_API_KEY")

    client = AsyncOpenAI(
        api_key=api_key,
        base_url=os.getenv(
            "EMBEDDING_BASE_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        ),
        timeout=int(os.getenv("EMBEDDING_TIMEOUT", "30")),
    )
    response = await client.embeddings.create(
        model=os.getenv("EMBEDDING_MODEL", "text-embedding-v4"),
        input=[
            "AI coding agents 的主要风险是什么？",
            "AI coding agents may introduce insecure code and dependency risks.",
        ],
    )

    vectors = [list(item.embedding) for item in response.data]
    print("num_vectors =", len(vectors))
    print("dimension =", len(vectors[0]) if vectors else 0)
    print("first_5_values =", vectors[0][:5] if vectors else [])


if __name__ == "__main__":
    asyncio.run(main())
