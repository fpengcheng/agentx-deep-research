"""Quick smoke test for URL policy + fetch reliability decisions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from open_deep_research.ingestion.fetch_observability import FetchObservability
from open_deep_research.ingestion.fetcher import DocumentFetcher
from open_deep_research.ingestion.url_policy import decide_fetch_action


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urls", nargs="+", required=True)
    parser.add_argument("--proxy", help="Optional proxy URL for fetch fallback.")
    parser.add_argument(
        "--trace-dir",
        default="data/fetch_reliability_smoke",
        help="Output directory for fetch events and summary.",
    )
    parser.add_argument("--connect-timeout", type=float, default=8.0)
    parser.add_argument("--read-timeout", type=float, default=30.0)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    trace_dir = Path(args.trace_dir)
    trace_dir.mkdir(parents=True, exist_ok=True)
    fetcher = DocumentFetcher(
        artifact_dir=trace_dir / "artifacts",
        connect_timeout=args.connect_timeout,
        read_timeout=args.read_timeout,
        proxy_url=args.proxy,
        enable_proxy_fallback=bool(args.proxy),
    )
    observability = FetchObservability(trace_dir)
    summary = {
        "total_urls": len(args.urls),
        "direct_success": 0,
        "proxy_success": 0,
        "snippet_fallback": 0,
        "dropped": 0,
        "bad_url_cache_hit": 0,
        "total_connect_timeout_ms": 0,
        "estimated_saved_ms": 0,
    }

    for url in args.urls:
        decision = decide_fetch_action(url)
        if decision.action in {"snippet_fallback", "drop"}:
            summary["snippet_fallback" if decision.action == "snippet_fallback" else "dropped"] += 1
            observability.append_event(
                {
                    "event": "fetch_result",
                    "url": url,
                    "normalized_url": decision.normalized_url,
                    "channel": "policy",
                    "status": decision.action,
                    "elapsed_ms": 0,
                    "error_type": decision.reason,
                    "fallback_next": "snippet_fallback" if decision.action == "snippet_fallback" else "drop",
                }
            )
            print(f"url={url} action={decision.action} elapsed=0.0s")
            continue

        observability.append_event(
            {
                "event": "fetch_attempt",
                "url": url,
                "normalized_url": decision.normalized_url,
                "channel": "direct",
                "connect_timeout": args.connect_timeout,
                "read_timeout": args.read_timeout,
                "proxy_enabled": bool(args.proxy),
            }
        )
        result = fetcher.fetch(decision.normalized_url)
        elapsed_s = round((result.fetch_time_ms or 0) / 1000.0, 3)
        status = "success" if result.error is None else "failed"
        if result.error is None and result.fetch_channel == "direct":
            summary["direct_success"] += 1
        elif result.error is None and result.fetch_channel == "proxy":
            summary["proxy_success"] += 1
        elif decision.action == "fetch_direct_first" and result.error is not None:
            summary["dropped"] += 1
        if result.error_type == "connect_timeout":
            summary["total_connect_timeout_ms"] += int(result.fetch_time_ms or 0)
        observability.append_event(
            {
                "event": "fetch_result",
                "url": url,
                "normalized_url": decision.normalized_url,
                "channel": result.fetch_channel,
                "status": status,
                "elapsed_ms": result.fetch_time_ms or 0,
                "error_type": result.error_type,
                "failure_reason": result.error,
                "fallback_next": None,
            }
        )
        if result.error is None and result.fetch_channel == "proxy":
            action = "direct_failed_proxy_success"
        elif result.error is None:
            action = "direct_success"
        else:
            action = f"{result.fetch_channel}_failed"
        print(f"url={url} action={action} elapsed={elapsed_s}s")

    observability.write_summary(summary)
    print("summary:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
