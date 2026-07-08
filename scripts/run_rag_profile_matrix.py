#!/usr/bin/env python
"""Plan or run DRB cases across RAG profiles and export evidence metrics."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from check_verified_rag_trace import (
    TRACE_ARTIFACTS,
)
from check_verified_rag_trace import (
    build_summary as build_trace_summary,
)

from open_deep_research.configuration import RAG_PROFILE_OVERRIDES
from open_deep_research.eval import compute_rag_metrics
from open_deep_research.eval.rag_metrics import write_rag_metrics
from open_deep_research.evidence import EvidenceStore

DEFAULT_CASES = "drb_008,drb_069,drb_072"
DEFAULT_PROFILES = "baseline,dag_fulltext,dag_fulltext_claim_bound,dag_fulltext_claim_bound_verified"
VERIFIED_PROFILE = "dag_fulltext_claim_bound_verified"
MATRIX_METRIC_FIELDS = [
    "full_text_evidence_ratio",
    "citation_validity_rate",
    "claim_support_rate",
    "unsupported_after_repair",
    "claims_repaired_with_new_evidence",
    "dropped_by_writer_budget",
    "task_evidence_precision",
    "duplicate_task_ratio",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default=DEFAULT_CASES, help="Comma-separated DRB case ids.")
    parser.add_argument("--profiles", default=DEFAULT_PROFILES, help="Comma-separated RAG profile names.")
    parser.add_argument(
        "--output-dir",
        default="data/eval_results/rag_profile_matrix",
        help="Directory for matrix plan, per-cell summaries, and metrics.",
    )
    parser.add_argument(
        "--base-config",
        help="Optional JSON config whose configurable block is merged into every profile config.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually run agent cells. Omit for a no-API dry-run plan.",
    )
    parser.add_argument(
        "--resume-agent",
        action="store_true",
        help="Pass --resume-agent to the DRB mini-eval runner.",
    )
    parser.add_argument(
        "--agent-timeout-seconds",
        type=int,
        default=None,
        help="Optional per-question timeout passed to the DRB mini-eval runner.",
    )
    parser.add_argument(
        "--stop-on-failure",
        action="store_true",
        help="Stop matrix execution after the first failed subprocess.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cases = _split_csv(args.cases)
    profiles = _split_csv(args.profiles)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    config_dir = output_dir / "configs"
    run_base_dir = output_dir / "drb_mini_eval_runs"
    config_dir.mkdir(parents=True, exist_ok=True)
    run_base_dir.mkdir(parents=True, exist_ok=True)

    base_config = _load_base_config(args.base_config)
    cells = []
    for case_id in cases:
        for profile in profiles:
            experiment_name = _experiment_name(case_id=case_id, profile=profile)
            config_path = _write_profile_config(
                config_dir=config_dir,
                profile=profile,
                base_config=base_config,
            )
            command = _build_run_command(
                case_id=case_id,
                experiment_name=experiment_name,
                config_path=config_path,
                run_base_dir=run_base_dir,
                args=args,
            )
            cell = {
                "case_id": case_id,
                "profile": profile,
                "experiment_name": experiment_name,
                "config_path": str(config_path),
                "command": command,
                "status": "planned",
                "cell_dir": str(_cell_dir(output_dir, case_id, profile)),
            }
            cells.append(cell)

    if args.execute:
        for cell in cells:
            _run_cell(cell=cell, output_dir=output_dir, run_base_dir=run_base_dir)
            if args.stop_on_failure and cell["status"] != "success":
                break

    payload = _build_summary(
        output_dir=output_dir,
        cases=cases,
        profiles=profiles,
        dry_run=not args.execute,
        cells=cells,
    )
    _write_json(output_dir / "summary.json", payload)
    (output_dir / "summary.md").write_text(_render_summary_markdown(payload), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _load_base_config(path: str | None) -> dict[str, Any]:
    if not path:
        return {"configurable": {}}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("--base-config must contain a JSON object.")
    configurable = payload.get("configurable", {})
    if configurable is not None and not isinstance(configurable, dict):
        raise ValueError("--base-config configurable must be a JSON object.")
    return {"configurable": dict(configurable or {})}


def _write_profile_config(
    *,
    config_dir: Path,
    profile: str,
    base_config: dict[str, Any],
) -> Path:
    base_configurable = dict(base_config.get("configurable") or {})
    profile_defaults = dict(RAG_PROFILE_OVERRIDES.get(profile, {}))
    config = {"configurable": {**profile_defaults, **base_configurable}}
    config["configurable"]["rag_profile"] = profile
    config["configurable"].setdefault("allow_clarification", False)
    path = config_dir / f"{_sanitize(profile)}.json"
    _write_json(path, config)
    return path


def _build_run_command(
    *,
    case_id: str,
    experiment_name: str,
    config_path: Path,
    run_base_dir: Path,
    args: argparse.Namespace,
) -> list[str]:
    command = [
        sys.executable,
        "tests/drb_mini_eval/run_agent.py",
        "--experiment-name",
        experiment_name,
        "--config-file",
        str(config_path),
        "--output-dir",
        str(run_base_dir),
        "--question-id",
        case_id,
    ]
    if args.resume_agent:
        command.append("--resume-agent")
    if args.agent_timeout_seconds:
        command.extend(["--agent-timeout-seconds", str(args.agent_timeout_seconds)])
    return command


def _run_cell(*, cell: dict[str, Any], output_dir: Path, run_base_dir: Path) -> None:
    cell_dir = _cell_dir(output_dir, cell["case_id"], cell["profile"])
    cell_dir.mkdir(parents=True, exist_ok=True)
    _write_json(cell_dir / "command.json", {"command": cell["command"]})
    completed = subprocess.run(
        cell["command"],
        text=True,
        capture_output=True,
        cwd=Path(__file__).resolve().parents[1],
        check=False,
    )
    (cell_dir / "stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (cell_dir / "stderr.txt").write_text(completed.stderr, encoding="utf-8")
    cell["returncode"] = completed.returncode
    if completed.returncode != 0:
        cell["status"] = "failed"
        return
    run_row = _load_single_run_row(
        run_base_dir=run_base_dir,
        experiment_name=cell["experiment_name"],
    )
    _write_json(cell_dir / "run_row.json", run_row)
    final_report = str(run_row.get("final_report") or "")
    (cell_dir / "final_report.md").write_text(final_report, encoding="utf-8")
    trace_dir = Path(str(run_row.get("trace_dir") or ""))
    evidence_db = trace_dir / "evidence.db"
    if not evidence_db.exists():
        cell["status"] = "success_no_evidence_db"
        return
    _copy_trace_artifacts(trace_dir=trace_dir, cell_dir=cell_dir)
    shutil.copy2(evidence_db, cell_dir / "evidence.db")
    final_report_path = cell_dir / "final_report.md"
    metrics = compute_rag_metrics(
        store=EvidenceStore(str(evidence_db)),
        run_id=str(run_row.get("thread_id") or ""),
        final_report=final_report,
        rag_profile=str(cell["profile"]),
        compression_trace=_load_json(cell_dir / "compression_trace.json"),
        task_evidence_metrics=_load_json(cell_dir / "task_evidence_metrics.json"),
    )
    _apply_citation_trace_metrics(
        metrics,
        _load_json(cell_dir / "citation_render_trace.json"),
    )
    write_rag_metrics(metrics=metrics, output_path=cell_dir / "rag_metrics.json")
    cell["rag_metrics"] = _metric_digest(metrics.to_dict())
    cell["status"] = "success" if run_row.get("success") else "agent_failed"
    cell["rag_metrics_path"] = str(cell_dir / "rag_metrics.json")
    trace_check = _write_verified_trace_check(
        cell_dir=cell_dir,
        run_id=str(run_row.get("thread_id") or ""),
        final_report_path=final_report_path,
    )
    cell["verified_trace_check_path"] = str(cell_dir / "verified_trace_check.json")
    cell["verified_trace_valid"] = bool(trace_check["is_valid_verified_trace"])
    cell["verified_trace_missing_count"] = len(trace_check.get("missing") or [])
    if (
        cell["profile"] == VERIFIED_PROFILE
        and cell["status"] == "success"
        and not cell["verified_trace_valid"]
    ):
        cell["status"] = "verified_trace_incomplete"


def _copy_trace_artifacts(*, trace_dir: Path, cell_dir: Path) -> None:
    for name in TRACE_ARTIFACTS:
        source = trace_dir / name
        if source.exists():
            shutil.copy2(source, cell_dir / name)


def _write_verified_trace_check(
    *,
    cell_dir: Path,
    run_id: str,
    final_report_path: Path,
) -> dict[str, Any]:
    summary = build_trace_summary(
        SimpleNamespace(
            db=str(cell_dir / "evidence.db"),
            run_id=run_id,
            final_report=str(final_report_path),
            trace_dir=str(cell_dir),
            strict=False,
        )
    )
    _write_json(cell_dir / "verified_trace_check.json", summary)
    return summary


def _apply_citation_trace_metrics(metrics: Any, citation_trace: Any) -> None:
    """Preserve pre-render citation counts when reports have numeric references."""

    if not isinstance(citation_trace, dict):
        return
    marker_count = citation_trace.get("citation_marker_count")
    valid_marker_count = citation_trace.get("valid_citation_marker_count")
    invalid_marker_count = citation_trace.get("invalid_citation_marker_count")
    if isinstance(marker_count, int):
        metrics.citation_marker_count = marker_count
    if isinstance(valid_marker_count, int):
        metrics.valid_citation_marker_count = valid_marker_count
    if isinstance(invalid_marker_count, int):
        metrics.invalid_citation_marker_count = invalid_marker_count
    validity_rate = citation_trace.get("citation_validity_rate")
    if isinstance(validity_rate, int | float):
        metrics.citation_validity_rate = float(validity_rate)
    cited_chunk_ids = citation_trace.get("cited_chunk_ids")
    if isinstance(cited_chunk_ids, list):
        metrics.cited_chunk_count = len(cited_chunk_ids)
    cited_document_ids = citation_trace.get("cited_document_ids")
    if isinstance(cited_document_ids, list):
        metrics.cited_document_count = len(cited_document_ids)
    cited_domain_count = citation_trace.get("cited_domain_count")
    if isinstance(cited_domain_count, int):
        metrics.cited_domain_count = cited_domain_count


def _load_single_run_row(*, run_base_dir: Path, experiment_name: str) -> dict[str, Any]:
    results_path = run_base_dir / experiment_name / "runs" / "results.jsonl"
    if not results_path.exists():
        raise FileNotFoundError(f"Run results not found: {results_path}")
    rows = [
        json.loads(line)
        for line in results_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(rows) != 1:
        raise ValueError(f"Expected exactly one run row in {results_path}, got {len(rows)}.")
    return rows[0]


def _build_summary(
    *,
    output_dir: Path,
    cases: list[str],
    profiles: list[str],
    dry_run: bool,
    cells: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": "rag_profile_matrix_v1",
        "output_dir": str(output_dir),
        "dry_run": dry_run,
        "cases": cases,
        "profiles": profiles,
        "cell_count": len(cells),
        "success_count": len([cell for cell in cells if cell["status"] == "success"]),
        "planned_count": len([cell for cell in cells if cell["status"] == "planned"]),
        "failed_count": len([cell for cell in cells if cell["status"] == "failed"]),
        "verified_trace_valid_count": len(
            [cell for cell in cells if cell.get("verified_trace_valid") is True]
        ),
        "verified_trace_incomplete_count": len(
            [cell for cell in cells if cell["status"] == "verified_trace_incomplete"]
        ),
        "profile_metric_summary": _profile_metric_summary(
            profiles=profiles,
            cells=cells,
        ),
        "cells": cells,
    }


def _render_summary_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# RAG Profile Matrix",
        "",
        f"- dry_run: {str(payload['dry_run']).lower()}",
        f"- cell_count: {payload['cell_count']}",
        f"- success_count: {payload['success_count']}",
        f"- failed_count: {payload['failed_count']}",
        f"- verified_trace_valid_count: {payload['verified_trace_valid_count']}",
        f"- verified_trace_incomplete_count: {payload['verified_trace_incomplete_count']}",
        "",
        "## Profile Averages",
        "",
        "| profile | completed_cells | fulltext_ratio | citation_validity | claim_support | task_precision | duplicate_ratio | unsupported_after_repair | repaired_claims |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for profile, summary in payload.get("profile_metric_summary", {}).items():
        averages = summary.get("averages") if isinstance(summary, dict) else {}
        if not isinstance(averages, dict):
            averages = {}
        lines.append(
            "| "
            f"{profile} | "
            f"{summary.get('completed_cells', 0) if isinstance(summary, dict) else 0} | "
            f"{_format_metric(averages.get('full_text_evidence_ratio'))} | "
            f"{_format_metric(averages.get('citation_validity_rate'))} | "
            f"{_format_metric(averages.get('claim_support_rate'))} | "
            f"{_format_metric(averages.get('task_evidence_precision'))} | "
            f"{_format_metric(averages.get('duplicate_task_ratio'))} | "
            f"{_format_metric(averages.get('unsupported_after_repair'))} | "
            f"{_format_metric(averages.get('claims_repaired_with_new_evidence'))} |"
        )
    lines.extend(
        [
            "",
            "## Cells",
            "",
        ]
    )
    lines.extend(
        [
            "| case_id | profile | status | fulltext_ratio | citation_validity | claim_support | task_precision | duplicate_ratio | unsupported_after_repair | verified_trace_valid | missing |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for cell in payload["cells"]:
        metrics = cell.get("rag_metrics") if isinstance(cell.get("rag_metrics"), dict) else {}
        lines.append(
            "| "
            f"{cell['case_id']} | "
            f"{cell['profile']} | "
            f"{cell['status']} | "
            f"{_format_metric(metrics.get('full_text_evidence_ratio'))} | "
            f"{_format_metric(metrics.get('citation_validity_rate'))} | "
            f"{_format_metric(metrics.get('claim_support_rate'))} | "
            f"{_format_metric(metrics.get('task_evidence_precision'))} | "
            f"{_format_metric(metrics.get('duplicate_task_ratio'))} | "
            f"{_format_metric(metrics.get('unsupported_after_repair'))} | "
            f"{cell.get('verified_trace_valid', '')} | "
            f"{cell.get('verified_trace_missing_count', '')} |"
        )
    return "\n".join(lines) + "\n"


def _metric_digest(metrics: dict[str, Any]) -> dict[str, Any]:
    return {field: metrics.get(field) for field in MATRIX_METRIC_FIELDS}


def _profile_metric_summary(
    *,
    profiles: list[str],
    cells: list[dict[str, Any]],
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for profile in profiles:
        profile_cells = [cell for cell in cells if cell.get("profile") == profile]
        completed_cells = [
            cell
            for cell in profile_cells
            if cell.get("status") == "success"
            and isinstance(cell.get("rag_metrics"), dict)
        ]
        summary[profile] = {
            "cell_count": len(profile_cells),
            "completed_cells": len(completed_cells),
            "averages": {
                field: _average_metric(
                    [
                        cell["rag_metrics"].get(field)
                        for cell in completed_cells
                    ]
                )
                for field in MATRIX_METRIC_FIELDS
            },
        }
    return summary


def _average_metric(values: list[Any]) -> float | None:
    numeric_values = [
        float(value) for value in values if isinstance(value, int | float)
    ]
    if not numeric_values:
        return None
    return sum(numeric_values) / len(numeric_values)


def _format_metric(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _cell_dir(output_dir: Path, case_id: str, profile: str) -> Path:
    return output_dir / "cases" / _sanitize(case_id) / _sanitize(profile)


def _experiment_name(*, case_id: str, profile: str) -> str:
    return f"rag_profile_matrix__{_sanitize(case_id)}__{_sanitize(profile)}"


def _sanitize(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
