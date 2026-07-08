"""Precompute real chunk embeddings into an EvidenceStore DB."""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime

from dotenv import load_dotenv

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import EvidenceStore
from open_deep_research.evidence.document_models import ChunkEmbeddingRecord
from open_deep_research.evidence.embeddings import create_embedding_provider


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        required=True,
        help="Path to the SQLite EvidenceStore DB.",
    )
    parser.add_argument(
        "--provider",
        default="openai_compatible",
        help="Embedding provider name. Default: openai_compatible",
    )
    parser.add_argument(
        "--model",
        default="text-embedding-v4",
        help="Embedding model name. Default: text-embedding-v4",
    )
    parser.add_argument(
        "--scan-batch-size",
        type=int,
        default=500,
        help="Chunk-id lookup batch size when checking cache. Default: 500",
    )
    parser.add_argument(
        "--embed-batch-size",
        type=int,
        default=100,
        help="Number of missing chunks submitted per outer embedding call. Default: 100",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Optional cap on total chunks processed (for smoke tests).",
    )
    return parser.parse_args()


def _batched(values: list, batch_size: int):
    for index in range(0, len(values), batch_size):
        yield values[index : index + batch_size]


async def main() -> None:
    load_dotenv(".env")
    args = parse_args()
    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "evidence_store_path": args.db,
                "embedding_provider": args.provider,
                "embedding_model": args.model,
            }
        }
    )
    store = EvidenceStore(args.db)
    chunks = store.list_chunks()
    if args.limit is not None:
        chunks = chunks[: args.limit]
    if not chunks:
        print("No chunks found.")
        return

    provider = create_embedding_provider(configurable)
    try:
        chunk_ids = [chunk.chunk_id for chunk in chunks]
        cached_ids: set[str] = set()
        for batch_ids in _batched(chunk_ids, max(1, args.scan_batch_size)):
            cached = store.get_chunk_embeddings(
                batch_ids,
                provider.provider_name,
                provider.model_name,
            )
            cached_ids.update(cached)

        missing_chunks = [chunk for chunk in chunks if chunk.chunk_id not in cached_ids]
        print(
            {
                "provider": provider.provider_name,
                "model": provider.model_name,
                "total_chunks": len(chunks),
                "cached_chunks": len(cached_ids),
                "missing_chunks": len(missing_chunks),
            }
        )
        if not missing_chunks:
            return

        created_at = datetime.now(UTC).isoformat()
        written = 0
        for batch in _batched(missing_chunks, max(1, args.embed_batch_size)):
            vectors = await provider.embed_texts([chunk.text for chunk in batch])
            store.write_chunk_embeddings(
                [
                    ChunkEmbeddingRecord(
                        chunk_id=chunk.chunk_id,
                        embedding_provider=provider.provider_name,
                        embedding_model=provider.model_name,
                        embedding_dimension=len(vector),
                        vector=vector,
                        created_at=created_at,
                    )
                    for chunk, vector in zip(batch, vectors, strict=False)
                ]
            )
            written += len(batch)
            print(
                {
                    "written": written,
                    "remaining": max(0, len(missing_chunks) - written),
                }
            )
    finally:
        await provider.aclose()


if __name__ == "__main__":
    asyncio.run(main())
