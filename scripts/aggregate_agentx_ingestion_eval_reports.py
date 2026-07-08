#!/usr/bin/env python3
"""Aggregate AgentX ingestion eval reports from sharded benchmark runs."""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SUM_FIELDS = {
    "case_count",
    "success_count",
    "failure_count",
    "table_block_count",
    "image_block_count",
    "chunk_count",
    "table_chunk_count",
    "image_chunk_count",
    "position_chunk_count",
    "media_chunk_count",
    "oversized_chunk_count",
    "vlm_enabled_case_count",
    "vlm_event_count",
    "vlm_success_count",
    "vlm_skipped_count",
    "vlm_failed_count",
    "pdf_case_count",
    "pdf_deepdoc_selected_count",
    "pdf_fallback_count",
    "text_retrieval_query_count",
    "text_retrieval_hit_count",
    "table_retrieval_query_count",
    "table_retrieval_hit_count",
    "image_retrieval_query_count",
    "image_retrieval_hit_count",
    "media_description_retrieval_query_count",
    "media_description_retrieval_hit_count",
    "resolvable_chunk_count",
    "unresolved_chunk_count",
    "trace_required_chunk_count",
    "page_trace_chunk_count",
    "media_artifact_resolvable_count",
    "media_artifact_missing_count",
    "table_block_without_chunk_count",
    "image_block_without_chunk_count",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--report",
        action="append",
        default=[],
        help="Path or glob for ingestion_eval_report.json. Can be repeated.",
    )
    parser.add_argument(
        "--runs-dir",
        action="append",
        default=[],
        help="Directory or glob containing shard run directories with ingestion_eval_report.json.",
    )
    parser.add_argument(
        "--output",
        default="data/agentx_ingestion_eval/runs/aggregate/ingestion_eval_aggregate_report.json",
        help="Output aggregate report path.",
    )
    parser.add_argument(
        "--expected-case-count",
        type=int,
        default=0,
        help="Fail if aggregate case_count does not match this value.",
    )
    parser.add_argument("--fail-on-fallback", action="store_true")
    parser.add_argument("--fail-on-retrieval-miss", action="store_true")
    parser.add_argument("--fail-on-missing-media-artifact", action="store_true")
    parser.add_argument("--fail-on-media-chunk-mismatch", action="store_true")
    parser.add_argument("--fail-on-vlm-failure", action="store_true")
    args = parser.parse_args()

    report_paths = resolve_report_paths(args.report, args.runs_dir)
    if not report_paths:
        raise SystemExit("No ingestion eval reports found.")

    reports = [load_report(path) for path in report_paths]
    cases = [case for report in reports for case in report.get("cases") or []]
    summary = aggregate_summary(reports)
    duplicate_case_ids = duplicate_ids(cases)
    summary["report_count"] = len(reports)
    summary["duplicate_case_id_count"] = len(duplicate_case_ids)

    aggregate = {
        "schema_version": "agentx-ingestion-eval-aggregate-report-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "reports": [str(path) for path in report_paths],
        "summary": summary,
        "duplicate_case_ids": duplicate_case_ids,
        "cases": cases,
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Aggregate report: {output}")

    failures = acceptance_failures(summary=summary, args=args)
    if failures:
        print(json.dumps({"acceptance_failures": failures}, ensure_ascii=False, indent=2))
        sys.exit(2)


def resolve_report_paths(report_patterns: list[str], run_patterns: list[str]) -> list[Path]:
    paths: list[Path] = []
    for pattern in report_patterns:
        paths.extend(Path(match) for match in glob.glob(pattern))
    for pattern in run_patterns:
        for match in glob.glob(pattern):
            path = Path(match)
            if path.is_dir():
                candidate = path / "ingestion_eval_report.json"
                if candidate.exists():
                    paths.append(candidate)
            elif path.name == "ingestion_eval_report.json":
                paths.append(path)
    return sorted({path.resolve() for path in paths})


def load_report(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "agentx-ingestion-eval-report-v1":
        raise ValueError(f"Unsupported report schema in {path}: {payload.get('schema_version')}")
    return payload


def aggregate_summary(reports: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {field: 0 for field in sorted(SUM_FIELDS)}
    skip_reasons: set[str] = set()
    for report in reports:
        source = report.get("summary") or {}
        for field in SUM_FIELDS:
            summary[field] += int(source.get(field) or 0)
        skip_reasons.update(str(reason) for reason in source.get("vlm_skip_reasons") or [])
    summary["vlm_skip_reasons"] = sorted(skip_reasons)
    return summary


def duplicate_ids(cases: list[dict[str, Any]]) -> list[str]:
    counts = Counter(str(case.get("case_id") or "") for case in cases if case.get("case_id"))
    return sorted(case_id for case_id, count in counts.items() if count > 1)


def acceptance_failures(*, summary: dict[str, Any], args: argparse.Namespace) -> list[str]:
    failures: list[str] = []
    if args.expected_case_count and int(summary.get("case_count") or 0) != args.expected_case_count:
        failures.append("expected_case_count")
    if int(summary.get("failure_count") or 0) > 0:
        failures.append("failure_count")
    if int(summary.get("duplicate_case_id_count") or 0) > 0:
        failures.append("duplicate_case_id_count")
    if args.fail_on_fallback and int(summary.get("pdf_fallback_count") or 0) > 0:
        failures.append("pdf_fallback_count")
    if args.fail_on_retrieval_miss:
        for prefix in ("text", "table", "image", "media_description"):
            query_count = int(summary.get(f"{prefix}_retrieval_query_count") or 0)
            hit_count = int(summary.get(f"{prefix}_retrieval_hit_count") or 0)
            if hit_count < query_count:
                failures.append(f"{prefix}_retrieval_miss")
        if int(summary.get("unresolved_chunk_count") or 0) > 0:
            failures.append("unresolved_chunk_count")
    if args.fail_on_missing_media_artifact and int(summary.get("media_artifact_missing_count") or 0) > 0:
        failures.append("media_artifact_missing_count")
    if args.fail_on_media_chunk_mismatch:
        if int(summary.get("table_block_without_chunk_count") or 0) > 0:
            failures.append("table_block_without_chunk_count")
        if int(summary.get("image_block_without_chunk_count") or 0) > 0:
            failures.append("image_block_without_chunk_count")
    if args.fail_on_vlm_failure and int(summary.get("vlm_failed_count") or 0) > 0:
        failures.append("vlm_failed_count")
    return failures


if __name__ == "__main__":
    main()
