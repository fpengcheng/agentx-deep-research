"""Inspect document-backed RAG tables in an EvidenceStore database."""

from __future__ import annotations

import argparse
import json

from open_deep_research.evidence import EvidenceStore


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Path to evidence.db")
    parser.add_argument(
        "--run-id",
        default="default",
        help="Run/thread id for run-scoped retrieval, score, claim, and support counts",
    )
    parser.add_argument(
        "--human",
        action="store_true",
        help="Print compact human-readable counts instead of JSON",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    store = EvidenceStore(args.db)
    trace = store.export_rag_trace(args.run_id)
    counts = trace["counts"]
    if args.human:
        print(f"run_id: {trace['run_id']}")
        for key in sorted(counts):
            print(f"{key}: {counts[key]}")
        return
    print(json.dumps({"run_id": trace["run_id"], "counts": counts}, sort_keys=True))


if __name__ == "__main__":
    main()
