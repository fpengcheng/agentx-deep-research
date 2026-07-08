"""Export RAG metrics and optional trace snapshot from an EvidenceStore database."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

from check_verified_rag_trace import build_summary as build_trace_summary

from open_deep_research.eval import compute_rag_metrics
from open_deep_research.eval.rag_metrics import write_rag_metrics
from open_deep_research.evidence import EvidenceStore


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Path to evidence.db")
    parser.add_argument("--run-id", required=True, help="Run/thread id to evaluate")
    parser.add_argument(
        "--final-report",
        help="Optional final report markdown containing [[cite:CHUNK_ID]] markers",
    )
    parser.add_argument(
        "--rag-profile",
        default="unknown",
        help="RAG profile label to include in the exported metrics",
    )
    parser.add_argument(
        "--output",
        default="rag_metrics.json",
        help="Metrics JSON output path",
    )
    parser.add_argument(
        "--trace-output",
        help="Optional output path for store.export_rag_trace(run_id)",
    )
    parser.add_argument(
        "--trace-dir",
        help="Optional artifact directory containing verified RAG trace files.",
    )
    parser.add_argument(
        "--verified-trace-output",
        help="Optional output path for check_verified_rag_trace summary JSON.",
    )
    parser.add_argument(
        "--strict-verified-trace",
        action="store_true",
        help="Exit non-zero when --verified-trace-output finds an incomplete trace.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = ""
    if args.final_report:
        report = Path(args.final_report).read_text(encoding="utf-8")

    store = EvidenceStore(args.db)
    metrics = compute_rag_metrics(
        store=store,
        run_id=args.run_id,
        final_report=report,
        rag_profile=args.rag_profile,
        compression_trace=_load_compression_trace(Path(args.trace_dir) if args.trace_dir else None),
        task_evidence_metrics=_load_task_evidence_metrics(
            Path(args.trace_dir) if args.trace_dir else None
        ),
    )
    write_rag_metrics(metrics=metrics, output_path=args.output)
    _ensure_trace_metrics_artifact(
        metrics_output=Path(args.output),
        trace_dir=Path(args.trace_dir) if args.trace_dir else None,
    )

    if args.trace_output:
        trace_path = Path(args.trace_output)
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        trace_path.write_text(
            json.dumps(
                store.export_rag_trace(args.run_id),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )

    verified_trace_summary = None
    if args.verified_trace_output:
        verified_trace_summary = _write_verified_trace_summary(
            db=args.db,
            run_id=args.run_id,
            final_report=args.final_report,
            trace_dir=args.trace_dir,
            output_path=args.verified_trace_output,
        )

    print(json.dumps(metrics.to_dict(), ensure_ascii=False, sort_keys=True))
    if (
        args.strict_verified_trace
        and verified_trace_summary is not None
        and not verified_trace_summary["is_valid_verified_trace"]
    ):
        sys.exit(1)


def _ensure_trace_metrics_artifact(
    *,
    metrics_output: Path,
    trace_dir: Path | None,
) -> None:
    if trace_dir is None:
        return
    trace_metrics_path = trace_dir / "rag_metrics.json"
    if metrics_output.resolve() == trace_metrics_path.resolve():
        return
    trace_metrics_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(metrics_output, trace_metrics_path)


def _load_compression_trace(trace_dir: Path | None) -> list[dict] | dict | None:
    if trace_dir is None:
        return None
    path = trace_dir / "compression_trace.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, list | dict) else None


def _load_task_evidence_metrics(trace_dir: Path | None) -> dict | None:
    if trace_dir is None:
        return None
    path = trace_dir / "task_evidence_metrics.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _write_verified_trace_summary(
    *,
    db: str,
    run_id: str,
    final_report: str | None,
    trace_dir: str | None,
    output_path: str,
) -> dict:
    summary = build_trace_summary(
        SimpleNamespace(
            db=db,
            run_id=run_id,
            final_report=final_report,
            trace_dir=trace_dir,
            strict=False,
        )
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return summary


if __name__ == "__main__":
    main()
