"""Batch-export evidence-layer RAG metrics for local evidence.db traces."""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from check_verified_rag_trace import TRACE_ARTIFACTS
from check_verified_rag_trace import build_summary as build_trace_summary

from open_deep_research.eval import compute_rag_metrics
from open_deep_research.eval.rag_metrics import write_rag_metrics
from open_deep_research.evidence import EvidenceStore

METRIC_GROUPS = {
    "ingestion": [
        "fetch_success_rate",
        "fetch_failure_rate",
        "parser_success_rate",
        "avg_fetch_time_ms",
        "p95_fetch_time_ms",
        "cache_hit_rate",
        "oversized_document_count",
        "html_low_content_ratio",
        "pdf_empty_page_ratio_avg",
        "clean_raw_ratio_avg",
        "parser_warning_count",
    ],
    "chunk": [
        "avg_chunk_tokens",
        "p50_chunk_tokens",
        "p95_chunk_tokens",
        "low_content_chunk_ratio",
        "duplicate_chunk_ratio",
        "section_title_coverage",
        "page_num_coverage",
        "parent_chunk_count",
        "child_chunk_count",
        "table_chunk_count",
        "block_integrity_avg",
        "size_compliance_avg",
    ],
    "evidence_funnel": [
        "retrieved_chunk_count",
        "eligible_chunk_count",
        "compressed_chunk_count",
        "writer_selected_chunk_count",
        "cited_chunk_count",
        "claim_bound_chunk_count",
        "dropped_by_low_content",
        "dropped_by_source_constraint",
        "dropped_by_source_family",
        "dropped_by_low_score",
        "dropped_by_mmr_redundancy",
        "dropped_by_document_limit",
        "dropped_by_domain_limit",
        "dropped_by_writer_budget",
    ],
    "source_gate": [
        "raw_candidate_count",
        "rejected_by_low_content",
        "rejected_by_source_constraint",
        "rejected_by_source_family",
        "rejected_by_missing_metadata",
        "eligible_candidate_count",
        "source_gate_recall_loss_estimate",
    ],
    "citation": [
        "citation_marker_count",
        "valid_citation_marker_count",
        "invalid_citation_marker_count",
        "citation_validity_rate",
        "source_compliance_rate",
        "cited_document_count",
        "cited_domain_count",
    ],
    "claim_support": [
        "claim_count",
        "claims_requiring_citation",
        "supported_claim_count",
        "partially_supported_claim_count",
        "unsupported_claim_count",
        "refuted_claim_count",
        "claim_support_rate",
        "unsupported_claim_rate",
        "average_chunks_per_claim",
    ],
    "repair": [
        "unsupported_before_repair",
        "unsupported_after_repair",
        "weakly_supported_before_repair",
        "weakly_supported_after_repair",
        "claims_deleted",
        "claims_downgraded",
        "claims_repaired_with_new_evidence",
        "gap_repair_attempt_count",
        "gap_repair_success_count",
        "gap_repair_success_rate",
    ],
    "cost": [
        "total_runtime_seconds",
        "search_call_count",
        "fetched_document_count",
        "parsed_pdf_count",
        "embedding_call_count",
        "llm_call_count",
        "verifier_call_count",
        "active_search_call_count",
    ],
    "task_evidence": [
        "task_count",
        "avg_queries_per_task",
        "retrieved_chunks_per_task",
        "selected_chunks_per_task",
        "cited_chunks_per_task",
        "task_evidence_precision",
        "coverage_gap_count_before_repair",
        "coverage_gap_count_after_repair",
        "duplicate_task_ratio",
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        action="append",
        default=[],
        help="Directory to scan recursively for evidence.db. Can be passed multiple times.",
    )
    parser.add_argument(
        "--db",
        action="append",
        default=[],
        help="Specific evidence.db path to evaluate. Can be passed multiple times.",
    )
    parser.add_argument(
        "--output",
        default="data/eval_results/rag_evidence_batch_metrics.json",
        help="Output JSON path for batch evidence metrics.",
    )
    parser.add_argument(
        "--include-empty",
        action="store_true",
        help="Include DBs with no identifiable run id by evaluating an inferred placeholder run id.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    db_paths = _collect_db_paths(roots=args.root, dbs=args.db)
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        for index, db_path in enumerate(db_paths):
            results.extend(
                _evaluate_db(
                    db_path=db_path,
                    tmp_root=tmp_root,
                    index=index,
                    include_empty=args.include_empty,
                )
            )

    summary = _summarize_results(results, db_count=len(db_paths))
    payload = {
        "schema_version": "rag_evidence_batch_v1",
        "summary": summary,
        "results": results,
    }
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _collect_db_paths(*, roots: list[str], dbs: list[str]) -> list[Path]:
    paths = [Path(item) for item in dbs]
    for root in roots:
        paths.extend(Path(root).rglob("evidence.db"))
    if not paths and not roots and not dbs:
        paths.extend(Path("data/eval_results").rglob("evidence.db"))
        paths.extend(Path("data/eval_cases").rglob("evidence.db"))
    unique: dict[str, Path] = {}
    for path in paths:
        if path.exists():
            unique[str(path)] = path
    return [unique[key] for key in sorted(unique)]


def _evaluate_db(
    *,
    db_path: Path,
    tmp_root: Path,
    index: int,
    include_empty: bool,
) -> list[dict[str, Any]]:
    tmp_db = tmp_root / f"evidence_{index}.db"
    shutil.copy2(db_path, tmp_db)
    store = EvidenceStore(str(tmp_db))
    manifest = _load_manifest(db_path.parent / "run_manifest.json")
    final_report_path = _find_final_report_path(db_path.parent)
    final_report = (
        final_report_path.read_text(encoding="utf-8")
        if final_report_path is not None
        else ""
    )
    run_ids = _infer_run_ids(db_path=tmp_db, manifest=manifest)
    if not run_ids and include_empty:
        run_ids = [_infer_placeholder_run_id(db_path, manifest)]
    if not run_ids:
        return [
            {
                "db_path": str(db_path),
                "trace_dir": str(db_path.parent),
                "status": "skipped",
                "skip_reason": "no_run_id_in_manifest_or_rag_tables",
                "counts": _table_counts(tmp_db),
            }
        ]

    results: list[dict[str, Any]] = []
    rag_profile = _manifest_rag_profile(manifest)
    for run_id in run_ids:
        metrics = compute_rag_metrics(
            store=store,
            run_id=run_id,
            final_report=final_report,
            rag_profile=rag_profile,
            compression_trace=_load_json_array(db_path.parent / "compression_trace.json"),
            task_evidence_metrics=_load_json_object(
                db_path.parent / "task_evidence_metrics.json"
            ),
        )
        metrics_payload = metrics.to_dict()
        verified_trace_check = _build_verified_trace_check(
            source_trace_dir=db_path.parent,
            tmp_root=tmp_root,
            tmp_db=tmp_db,
            run_id=run_id,
            final_report=final_report,
            metrics=metrics,
            index=index,
        )
        task_evidence_metrics = _load_json_object(
            db_path.parent / "task_evidence_metrics.json"
        )
        compression_drop_metrics = _load_compression_drop_metrics(db_path.parent)
        results.append(
            {
                "db_path": str(db_path),
                "trace_dir": str(db_path.parent),
                "run_id": run_id,
                "status": "evaluated",
                "pipeline_version": manifest.get("pipeline_version") if manifest else None,
                "rag_profile": rag_profile,
                "final_report_path": str(final_report_path) if final_report_path else None,
                "has_legacy_evidence": int(metrics_payload.get("total_evidence_count") or 0) > 0,
                "has_fulltext_rag_trace": _has_fulltext_rag_signal(metrics_payload),
                "has_claim_or_citation_trace": _has_claim_or_citation_signal(metrics_payload),
                "verified_trace_valid": verified_trace_check["is_valid_verified_trace"],
                "verified_trace_missing_count": len(verified_trace_check.get("missing") or []),
                "verified_trace_check": verified_trace_check,
                "counts": _table_counts(tmp_db),
                "metrics": metrics_payload,
                "compression_drop_metrics": compression_drop_metrics,
                "task_evidence_metrics": task_evidence_metrics,
            }
        )
    return results


def _find_final_report_path(trace_dir: Path) -> Path | None:
    for name in [
        "final_report.md",
        "after_report.md",
        "final_report_input_findings.md",
    ]:
        path = trace_dir / name
        if path.exists():
            return path
    return None


def _build_verified_trace_check(
    *,
    source_trace_dir: Path,
    tmp_root: Path,
    tmp_db: Path,
    run_id: str,
    final_report: str,
    metrics,
    index: int,
) -> dict[str, Any]:
    check_dir = tmp_root / f"trace_check_{index}_{_sanitize_filename(run_id)}"
    check_dir.mkdir(parents=True, exist_ok=True)
    for name in TRACE_ARTIFACTS:
        source = source_trace_dir / name
        if source.exists():
            shutil.copy2(source, check_dir / name)
    shutil.copy2(tmp_db, check_dir / "evidence.db")
    final_report_path = check_dir / "final_report.md"
    final_report_path.write_text(final_report, encoding="utf-8")
    write_rag_metrics(metrics=metrics, output_path=check_dir / "rag_metrics.json")
    return build_trace_summary(
        SimpleNamespace(
            db=str(check_dir / "evidence.db"),
            run_id=run_id,
            final_report=str(final_report_path),
            trace_dir=str(check_dir),
            strict=False,
        )
    )


def _sanitize_filename(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)


def _infer_run_ids(*, db_path: Path, manifest: dict[str, Any] | None) -> list[str]:
    run_ids: list[str] = []
    manifest_run_id = manifest.get("run_id") if manifest else None
    if manifest_run_id:
        run_ids.append(str(manifest_run_id))
    for table, column in [
        ("retrieval_events", "run_id"),
        ("claims", "run_id"),
        ("claim_support", "run_id"),
        ("chunk_scores", "run_id"),
    ]:
        run_ids.extend(_distinct_values(db_path=db_path, table=table, column=column))
    deduped: list[str] = []
    seen: set[str] = set()
    for run_id in run_ids:
        if not run_id or run_id in seen:
            continue
        seen.add(run_id)
        deduped.append(run_id)
    return deduped


def _distinct_values(*, db_path: Path, table: str, column: str) -> list[str]:
    if not _table_exists(db_path, table):
        return []
    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL"
        ).fetchall()
    return [str(row[0]) for row in rows if row[0]]


def _table_counts(db_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in [
        "evidence",
        "documents",
        "evidence_chunks",
        "retrieval_events",
        "chunk_scores",
        "claims",
        "claim_support",
    ]:
        counts[table] = _table_count(db_path, table)
    return counts


def _table_count(db_path: Path, table: str) -> int:
    if not _table_exists(db_path, table):
        return 0
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return int(row[0] or 0) if row else 0


def _table_exists(db_path: Path, table: str) -> bool:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
    return row is not None


def _load_manifest(path: Path) -> dict[str, Any] | None:
    payload = _load_json_object(path)
    return payload or None


def _load_json_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_json_array(path: Path) -> list[Any]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return payload if isinstance(payload, list) else []


def _load_compression_drop_metrics(trace_dir: Path) -> dict[str, int]:
    metrics = {
        "dropped_by_low_content": 0,
        "dropped_by_source_constraint": 0,
        "dropped_by_source_family": 0,
        "dropped_by_low_score": 0,
        "dropped_by_mmr_redundancy": 0,
        "dropped_by_document_limit": 0,
        "dropped_by_domain_limit": 0,
        "dropped_by_writer_budget": 0,
    }
    for entry in _load_json_array(trace_dir / "compression_trace.json"):
        if not isinstance(entry, dict):
            continue
        funnel = entry.get("compression_funnel_trace")
        if not isinstance(funnel, dict):
            continue
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_source_gate"),
            reason_map={
                "low_content": "dropped_by_low_content",
                "document_low_content": "dropped_by_low_content",
                "source_constraint_violation": "dropped_by_source_constraint",
                "source_constraint_score_too_low": "dropped_by_source_constraint",
                "source_family_not_allowed": "dropped_by_source_family",
            },
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_l1_score"),
            reason_map={"low_score": "dropped_by_low_score"},
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_mmr"),
            reason_map={"mmr_redundant": "dropped_by_mmr_redundancy"},
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_writer_limits"),
            reason_map={
                "document_limit": "dropped_by_document_limit",
                "domain_limit": "dropped_by_domain_limit",
                "writer_budget": "dropped_by_writer_budget",
            },
        )
    return metrics


def _stage_drops(funnel: dict[str, Any], stage_name: str) -> list[dict[str, Any]]:
    stage = funnel.get(stage_name)
    if not isinstance(stage, dict):
        return []
    drops = stage.get("dropped")
    return [item for item in drops if isinstance(item, dict)] if isinstance(drops, list) else []


def _add_drop_reasons(
    metrics: dict[str, int],
    *,
    drops: list[dict[str, Any]],
    reason_map: dict[str, str],
) -> None:
    for item in drops:
        key = reason_map.get(str(item.get("reason") or ""))
        if key:
            metrics[key] += 1


def _manifest_rag_profile(manifest: dict[str, Any] | None) -> str:
    if not manifest:
        return "unknown"
    config = manifest.get("config_snapshot")
    if isinstance(config, dict) and config.get("rag_profile"):
        return str(config["rag_profile"])
    return str(manifest.get("pipeline_version") or "unknown")


def _infer_placeholder_run_id(db_path: Path, manifest: dict[str, Any] | None) -> str:
    if manifest and manifest.get("run_id"):
        return str(manifest["run_id"])
    return db_path.parent.name


def _has_fulltext_rag_signal(metrics: dict[str, Any]) -> bool:
    signal_keys = [
        "num_documents",
        "num_chunks",
        "num_retrieval_events",
        "writer_selected_chunk_count",
    ]
    return any(int(metrics.get(key) or 0) > 0 for key in signal_keys)


def _has_claim_or_citation_signal(metrics: dict[str, Any]) -> bool:
    signal_keys = [
        "claim_count",
        "citation_marker_count",
    ]
    return any(int(metrics.get(key) or 0) > 0 for key in signal_keys)


def _summarize_results(results: list[dict[str, Any]], *, db_count: int) -> dict[str, Any]:
    evaluated = [result for result in results if result.get("status") == "evaluated"]
    legacy = [
        result
        for result in evaluated
        if result.get("has_legacy_evidence")
    ]
    fulltext = [
        result
        for result in evaluated
        if result.get("has_fulltext_rag_trace")
    ]
    claim_or_citation = [
        result
        for result in evaluated
        if result.get("has_claim_or_citation_trace")
    ]
    return {
        "db_count": db_count,
        "result_count": len(results),
        "evaluated_run_count": len(evaluated),
        "legacy_evidence_run_count": len(legacy),
        "fulltext_rag_run_count": len(fulltext),
        "claim_or_citation_run_count": len(claim_or_citation),
        "skipped_count": len([result for result in results if result.get("status") == "skipped"]),
        "macro_average_legacy_evidence_metrics": _macro_average_metrics(legacy),
        "macro_average_fulltext_rag_metrics": _macro_average_metrics(fulltext),
        "macro_average_claim_or_citation_metrics": _macro_average_metrics(claim_or_citation),
        "v3_macro_average_fulltext_rag_metrics_by_group": _macro_average_metric_groups(
            fulltext
        ),
        "verified_trace_valid_count": len(
            [result for result in evaluated if result.get("verified_trace_valid") is True]
        ),
        "verified_trace_incomplete_count": len(
            [result for result in evaluated if result.get("verified_trace_valid") is False]
        ),
    }


def _macro_average_metrics(results: list[dict[str, Any]]) -> dict[str, float]:
    metric_keys = [
        "full_text_evidence_ratio",
        "snippet_only_evidence_ratio",
        "claim_support_rate",
        "unsupported_claim_rate",
        "citation_validity_rate",
        "source_compliance_rate",
        "gap_repair_success_rate",
        "average_chunks_per_claim",
    ]
    if not results:
        return {}
    averages: dict[str, float] = {}
    for key in metric_keys:
        values = [
            float(result["metrics"].get(key) or 0.0)
            for result in results
            if isinstance(result.get("metrics"), dict)
        ]
        averages[key] = sum(values) / len(values) if values else 0.0
    return averages


def _macro_average_metric_groups(results: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    return {
        group_name: _macro_average_metric_keys(results, metric_keys)
        for group_name, metric_keys in METRIC_GROUPS.items()
    }


def _macro_average_metric_keys(
    results: list[dict[str, Any]],
    metric_keys: list[str],
) -> dict[str, float]:
    if not results:
        return {}
    averages: dict[str, float] = {}
    for key in metric_keys:
        values: list[float] = []
        for result in results:
            metrics = result.get("metrics")
            if not isinstance(metrics, dict):
                continue
            value = _result_metric_payload(result).get(key)
            if isinstance(value, int | float):
                values.append(float(value))
        averages[key] = sum(values) / len(values) if values else 0.0
    return averages


def _result_metric_payload(result: dict[str, Any]) -> dict[str, Any]:
    metrics = result.get("metrics")
    payload = dict(metrics) if isinstance(metrics, dict) else {}
    compression_drop_metrics = result.get("compression_drop_metrics")
    if isinstance(compression_drop_metrics, dict):
        payload.update(compression_drop_metrics)
    task_evidence_metrics = result.get("task_evidence_metrics")
    if isinstance(task_evidence_metrics, dict):
        payload.update(task_evidence_metrics)
    return payload


if __name__ == "__main__":
    main()
