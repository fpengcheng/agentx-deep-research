"""Test script for the unified search provider layer.

Usage::

    python scripts/test_search_provider.py --provider serper --query "RAG evaluation"
    python scripts/test_search_provider.py --chain serper,tavily,duckduckgo --query "..."
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import load_dotenv

load_dotenv(".env")

from open_deep_research.search import (  # noqa: E402
    SearchRequest,
    create_search_client,
)
from open_deep_research.search.errors import SearchError  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provider", default="serper", help="Single provider name (default: serper)")
    p.add_argument("--chain", help="Comma-separated provider chain, e.g. serper,tavily,duckduckgo")
    p.add_argument("--query", required=True, help="Search query")
    p.add_argument("--max-results", type=int, default=5)
    p.add_argument("--country", default="us")
    p.add_argument("--locale", default="en")
    p.add_argument("--json", action="store_true", help="Output as JSON")
    return p.parse_args()


async def main() -> None:
    args = parse_args()

    provider_names = (
        [name.strip() for name in args.chain.split(",") if name.strip()]
        if args.chain
        else [args.provider.strip()]
    )

    try:
        client = create_search_client(provider_names)
    except SearchError as exc:
        print(f"Failed to create search client: {exc}", file=sys.stderr)
        sys.exit(1)

    request = SearchRequest(
        query=args.query,
        max_results=args.max_results,
        country=args.country,
        locale=args.locale,
    )

    print(f"provider_chain: {provider_names}")
    print(f"query: {args.query}")
    print()

    try:
        response = await client.search(request)
    except SearchError as exc:
        print(f"search failed: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(response.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        print(f"provider: {response.provider}")
        print(f"cached: {response.cached}")
        if response.fallback_from:
            print(f"fallback_from: {response.fallback_from}")
        if response.latency_ms:
            print(f"latency_ms: {response.latency_ms:.0f}")
        print(f"result_count: {len(response.results)}")
        print()
        for i, result in enumerate(response.results, start=1):
            print(f"{i}. {result.title}")
            print(f"   {result.url}")
            if result.snippet:
                snippet = result.snippet[:200] + "..." if len(result.snippet) > 200 else result.snippet
                print(f"   {snippet}")
            print()


if __name__ == "__main__":
    asyncio.run(main())
