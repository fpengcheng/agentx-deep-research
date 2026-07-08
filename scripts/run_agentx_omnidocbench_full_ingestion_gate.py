#!/usr/bin/env python3
"""Prepare, run, and aggregate sharded OmniDocBench ingestion gates."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        default="data/agentx_ingestion_eval/omni_full",
        help="Root directory for shard manifests, shard runs, and aggregate report.",
    )
    parser.add_argument("--shard-count", type=int, default=8)
    parser.add_argument(
        "--shard-index",
        action="append",
        type=int,
        default=[],
        help="Run only these shard indexes. Can be repeated. Defaults to all shards.",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=999999,
        help="OmniDocBench sample size before sharding. Use 999999 for all available records.",
    )
    parser.add_argument(
        "--expected-case-count",
        type=int,
        default=None,
        help=(
            "Expected aggregate OmniDocBench case count for the final gate. "
            "Defaults to 1651 only for full all-shard runs."
        ),
    )
    parser.add_argument(
        "--selection-mode",
        choices=["coverage", "sequential"],
        default="sequential",
    )
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--force", action="store_true", help="Re-run shards even when reports exist.")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--run-only", action="store_true")
    parser.add_argument("--aggregate-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python executable used for child script invocations.",
    )
    args = parser.parse_args()

    if args.shard_count <= 0:
        raise SystemExit("--shard-count must be positive")
    if args.prepare_only and args.run_only:
        raise SystemExit("--prepare-only and --run-only are mutually exclusive")
    if args.aggregate_only and (args.prepare_only or args.run_only):
        raise SystemExit("--aggregate-only cannot be combined with prepare-only/run-only")

    root = Path(args.root)
    shards_dir = root / "shards"
    runs_dir = root / "runs"
    aggregate_path = root / "aggregate" / "ingestion_eval_aggregate_report.json"
    shard_indexes = args.shard_index or list(range(args.shard_count))
    expected_case_count = resolve_expected_case_count(args, shard_indexes)
    for index in shard_indexes:
        if index < 0 or index >= args.shard_count:
            raise SystemExit(f"Invalid shard index {index}; expected 0 <= index < {args.shard_count}")

    plan = {
        "root": str(root),
        "shard_count": args.shard_count,
        "shard_indexes": shard_indexes,
        "sample_size": args.sample_size,
        "expected_case_count": expected_case_count,
        "selection_mode": args.selection_mode,
        "offset": args.offset,
        "force": args.force,
        "prepare_only": args.prepare_only,
        "run_only": args.run_only,
        "aggregate_only": args.aggregate_only,
        "aggregate_path": str(aggregate_path),
    }
    print(json.dumps({"plan": plan}, ensure_ascii=False, indent=2))

    if not args.aggregate_only:
        for shard_index in shard_indexes:
            manifest = shards_dir / f"shard_{shard_index}" / "manifests" / "agentx_ingestion_eval_manifest.json"
            report = runs_dir / f"shard_{shard_index}" / "ingestion_eval_report.json"
            if not args.run_only:
                run_command(
                    [
                        args.python,
                        "scripts/prepare_agentx_ingestion_eval_dataset.py",
                        "--root",
                        str(shards_dir / f"shard_{shard_index}"),
                        "--omni-sample-size",
                        str(args.sample_size),
                        "--omni-selection-mode",
                        args.selection_mode,
                        "--omni-offset",
                        str(args.offset),
                        "--omni-shard-count",
                        str(args.shard_count),
                        "--omni-shard-index",
                        str(shard_index),
                        "--skip-local-fixtures",
                    ],
                    dry_run=args.dry_run,
                )
            if args.prepare_only:
                continue
            if report.exists() and not args.force:
                print(f"Skipping shard {shard_index}; report exists: {report}")
                continue
            run_command(
                [
                    args.python,
                    "scripts/run_agentx_ingestion_eval.py",
                    "--manifest",
                    str(manifest),
                    "--dataset",
                    "OmniDocBench",
                    "--fail-on-fallback",
                    "--fail-on-retrieval-miss",
                    "--fail-on-missing-media-artifact",
                    "--fail-on-media-chunk-mismatch",
                    "--output-dir",
                    str(runs_dir / f"shard_{shard_index}"),
                ],
                dry_run=args.dry_run,
            )

    if args.prepare_only:
        return
    run_command(
        [
            args.python,
            "scripts/aggregate_agentx_ingestion_eval_reports.py",
            "--runs-dir",
            str(runs_dir / "shard_*"),
            "--expected-case-count",
            str(expected_case_count),
            "--fail-on-fallback",
            "--fail-on-retrieval-miss",
            "--fail-on-missing-media-artifact",
            "--fail-on-media-chunk-mismatch",
            "--output",
            str(aggregate_path),
        ],
        dry_run=args.dry_run,
    )


def run_command(command: list[str], *, dry_run: bool) -> None:
    print("+ " + " ".join(command))
    if dry_run:
        return
    subprocess.run(command, check=True)


def resolve_expected_case_count(args: argparse.Namespace, shard_indexes: list[int]) -> int:
    if args.expected_case_count is not None:
        return args.expected_case_count
    is_full_run = (
        len(shard_indexes) == args.shard_count
        and args.sample_size >= 999999
        and args.offset == 0
    )
    return 1651 if is_full_run else 0


if __name__ == "__main__":
    main()
