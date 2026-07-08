#!/usr/bin/env python
"""Run a small reproducible ablation across no_red_blue, lite, and standard modes."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dotenv import load_dotenv

from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict

RESULT_FIELDS = [
    "case_id",
    "mode",
    "status",
    "total_claims",
    "claims_with_citation",
    "citation_coverage",
    "supported_claims",
    "weakly_supported_claims",
    "unsupported_claims",
    "contradicted_claims",
    "unsupported_claim_rate",
    "revision_verify_count",
    "revision_modify_count",
    "revision_delete_count",
    "revision_add_citation_count",
    "revision_human_review_count",
    "active_search_enabled",
    "active_search_count",
    "active_search_success_count",
    "active_search_error_count",
    "new_evidence_count",
    "verdict_changed_count",
    "action_changed_count",
    "latency_seconds",
    "estimated_cost",
    "artifact_dir",
]

MODES = {"no_red_blue", "lite", "standard", "standard_tavily"}
VERIFIER_METRIC_FIELDS = {
    "total_claims",
    "claims_with_citation",
    "citation_coverage",
    "supported_claims",
    "weakly_supported_claims",
    "unsupported_claims",
    "contradicted_claims",
    "unsupported_claim_rate",
    "revision_verify_count",
    "revision_modify_count",
    "revision_delete_count",
    "revision_add_citation_count",
    "revision_human_review_count",
    "latency_seconds",
    "estimated_cost",
}


class _DeterministicStructuredRedModel:
    """Deterministic structured-output stand-in for ablation runs."""

    def with_structured_output(self, *_args: Any, **_kwargs: Any) -> _DeterministicStructuredRedModel:
        return self

    def with_retry(self, **_kwargs: Any) -> _DeterministicStructuredRedModel:
        return self

    async def ainvoke(self, messages: list[Any]) -> RedVerdict:
        claim_id = "C1"
        for message in messages:
            for line in str(message.content).splitlines():
                if line.startswith("Claim ID: "):
                    claim_id = line.split(": ", 1)[1].strip()
                    break
        return RedVerdict(
            claim_id=claim_id,
            verdict="supported",
            issue_type="resolved_with_search",
            severity="low",
            reason="Deterministic ablation verifier resolved the claim after search.",
            suggested_action="VERIFY",
            confidence=0.84,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases-dir",
        default="data/eval_cases/red_blue_ablation",
        help="Directory containing fixed ablation cases.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/eval_results/red_blue_ablation",
        help="Directory where run artifacts and summaries are written.",
    )
    parser.add_argument(
        "--modes",
        default="no_red_blue,lite,standard",
        help="Comma-separated modes to run.",
    )
    parser.add_argument(
        "--search-provider",
        default=None,
        help="Optional override for search provider used by standard-like modes.",
    )
    return parser.parse_args()


def parse_modes(raw_modes: str) -> list[str]:
    modes = [mode.strip() for mode in raw_modes.split(",") if mode.strip()]
    invalid = [mode for mode in modes if mode not in MODES]
    if invalid:
        raise ValueError(f"Unsupported ablation modes: {', '.join(invalid)}")
    return modes


def load_case(case_dir: Path) -> dict[str, Any]:
    config_path = case_dir / "case_config.json"
    case_config = json.loads(config_path.read_text(encoding="utf-8"))
    search_provider_chain = case_config.get("search_provider_chain") or []
    search_provider = case_config.get("search_provider")
    if not search_provider and search_provider_chain:
        search_provider = str(search_provider_chain[0])
    findings_path = case_dir / "final_report_input_findings.md"
    return {
        "case_id": case_config["case_id"],
        "description": case_config.get("description", ""),
        "expected_active_search": bool(case_config.get("expected_active_search", False)),
        "expected_action_change": bool(case_config.get("expected_action_change", False)),
        "search_provider": search_provider or "local_mock",
        "case_dir": case_dir,
        "before_report_path": case_dir / "before_report.md",
        "evidence_db_path": case_dir / "evidence.db",
        "final_report_input_findings_path": findings_path if findings_path.exists() else None,
        "case_config_path": config_path,
    }


def default_row(case_id: str, mode: str, status: str, artifact_dir: Path) -> dict[str, Any]:
    row = {field: None for field in RESULT_FIELDS}
    row["case_id"] = case_id
    row["mode"] = mode
    row["status"] = status
    row["artifact_dir"] = str(artifact_dir)
    row["active_search_count"] = 0
    row["active_search_success_count"] = 0
    row["active_search_error_count"] = 0
    row["new_evidence_count"] = 0
    row["verdict_changed_count"] = 0
    row["action_changed_count"] = 0
    return row


def copy_case_inputs(case_data: dict[str, Any], run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(case_data["before_report_path"], run_dir / "before_report.md")
    shutil.copy2(case_data["evidence_db_path"], run_dir / "evidence.db")
    shutil.copy2(case_data["case_config_path"], run_dir / "case_config.json")
    findings_path = case_data.get("final_report_input_findings_path")
    if findings_path:
        shutil.copy2(findings_path, run_dir / "final_report_input_findings.md")


def build_verifier_config(
    *,
    mode: str,
    run_dir: Path,
    search_provider: str,
) -> dict[str, Any]:
    return {
        "configurable": {
            "red_blue_enabled": True,
            "red_blue_mode": "standard" if mode == "standard_tavily" else mode,
            "red_blue_enable_active_search": mode in {"standard", "standard_tavily"},
            "red_blue_max_claims": 50,
            "red_blue_max_claims_to_verify": 12,
            "red_blue_max_claims_to_revise": 6,
            "red_blue_verify_only_risky_claims": True,
            "red_blue_max_active_search_claims": 3,
            "red_blue_active_search_top_k": 5,
            "red_blue_active_search_timeout": 30,
            "red_blue_active_search_write_back": True,
            "red_blue_active_search_source_stage": "red_blue_active_search",
            "red_blue_enable_iterative_retrieval": False,
            "red_blue_max_retrieval_rounds": 0,
            "embedding_provider": "mock",
            "embedding_model": "text-embedding-v4",
            "embedding_fallback_provider": "mock",
            "search_provider": search_provider,
            "search_provider_chain": [search_provider],
            "search_provider_fallbacks": [],
            "final_report_model": "openai:gpt-4.1",
            "final_report_model_max_tokens": 1000,
            "evidence_store_path": str(run_dir / "evidence.db"),
        }
    }


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_estimated_cost(value: Any) -> float | None:
    if value in (None, "", 0, 0.0):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summarize_verifier_artifacts(case_id: str, mode: str, run_dir: Path) -> dict[str, Any]:
    row = default_row(case_id, mode, "failed", run_dir)
    audit_path = run_dir / "red_blue_audit.json"
    if not audit_path.exists():
        return row

    audit = read_json(audit_path)
    summary = audit.get("summary", {})
    actions = summary.get("revision_action_counts", {})
    trace_path = run_dir / "active_search_trace.json"
    active_search_trace = read_json(trace_path) if trace_path.exists() else None
    new_evidence_count = 0
    if active_search_trace:
        for record in active_search_trace.get("records", []):
            new_evidence_count += len(record.get("new_evidence_ids", []))

    row.update(
        {
            "status": audit.get("status", "failed"),
            "total_claims": summary.get("total_claims"),
            "claims_with_citation": summary.get("claims_with_citation"),
            "citation_coverage": summary.get("citation_coverage"),
            "supported_claims": summary.get("supported_claims"),
            "weakly_supported_claims": summary.get("weakly_supported_claims"),
            "unsupported_claims": summary.get("unsupported_claims"),
            "contradicted_claims": summary.get("contradicted_claims"),
            "unsupported_claim_rate": summary.get("unsupported_claim_rate"),
            "revision_verify_count": actions.get("VERIFY", 0),
            "revision_modify_count": actions.get("MODIFY", 0),
            "revision_delete_count": actions.get("DELETE", 0),
            "revision_add_citation_count": actions.get("ADD_CITATION", 0),
            "revision_human_review_count": actions.get("NEEDS_HUMAN_REVIEW", 0),
            "active_search_enabled": summary.get("active_search_enabled", False),
            "active_search_count": summary.get("active_search_count", 0),
            "active_search_success_count": summary.get("active_search_success_count", 0),
            "active_search_error_count": summary.get("active_search_error_count", 0),
            "new_evidence_count": new_evidence_count,
            "latency_seconds": summary.get("latency_seconds"),
            "estimated_cost": normalize_estimated_cost(summary.get("estimated_cost")),
        }
    )
    return row


def extract_claim_outcomes(audit: dict[str, Any]) -> dict[str, dict[str, str | None]]:
    outcomes: dict[str, dict[str, str | None]] = {}
    for claim_audit in audit.get("claim_audits", []):
        claim = claim_audit.get("claim", {})
        claim_id = claim.get("claim_id")
        if not claim_id:
            continue
        verdict_block = (
            claim_audit.get("verdict_after_search")
            or claim_audit.get("red_verdict")
            or {}
        )
        action_block = (
            claim_audit.get("action_after_search")
            or claim_audit.get("revision_action")
            or {}
        )
        outcomes[str(claim_id)] = {
            "verdict": verdict_block.get("verdict"),
            "action": action_block.get("action"),
        }
    return outcomes


def compute_change_counts(lite_audit: dict[str, Any] | None, compare_audit: dict[str, Any] | None) -> tuple[int, int]:
    if not lite_audit or not compare_audit:
        return 0, 0
    lite_outcomes = extract_claim_outcomes(lite_audit)
    compare_outcomes = extract_claim_outcomes(compare_audit)
    verdict_changed = 0
    action_changed = 0
    for claim_id, lite_values in lite_outcomes.items():
        compare_values = compare_outcomes.get(claim_id)
        if compare_values is None:
            continue
        if lite_values.get("verdict") != compare_values.get("verdict"):
            verdict_changed += 1
        if lite_values.get("action") != compare_values.get("action"):
            action_changed += 1
    return verdict_changed, action_changed


def csv_ready_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        field: ("" if row.get(field) is None else row.get(field))
        for field in RESULT_FIELDS
    }


def aggregate_mode_rows(rows: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    mode_rows = [row for row in rows if row["mode"] == mode and row["status"] == "success"]
    if mode == "no_red_blue":
        return {
            "mode": mode,
            "avg_unsupported_claim_rate": None,
            "avg_citation_coverage": None,
            "active_search_count": 0,
            "verdict_changed_count": 0,
            "action_changed_count": 0,
            "avg_latency_seconds": None,
            "avg_estimated_cost": None,
        }
    if not mode_rows:
        return {
            "mode": mode,
            "avg_unsupported_claim_rate": None,
            "avg_citation_coverage": None,
            "active_search_count": 0,
            "verdict_changed_count": 0,
            "action_changed_count": 0,
            "avg_latency_seconds": None,
            "avg_estimated_cost": None,
        }
    def _avg(field: str) -> float | None:
        values = [row[field] for row in mode_rows if row.get(field) is not None]
        if not values:
            return None
        return round(sum(float(value) for value in values) / len(values), 3)

    return {
        "mode": mode,
        "avg_unsupported_claim_rate": _avg("unsupported_claim_rate"),
        "avg_citation_coverage": _avg("citation_coverage"),
        "active_search_count": sum(int(row.get("active_search_count") or 0) for row in mode_rows),
        "verdict_changed_count": sum(int(row.get("verdict_changed_count") or 0) for row in mode_rows),
        "action_changed_count": sum(int(row.get("action_changed_count") or 0) for row in mode_rows),
        "avg_latency_seconds": _avg("latency_seconds"),
        "avg_estimated_cost": _avg("estimated_cost"),
    }


def format_metric(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def build_eval_summary(
    *,
    rows: list[dict[str, Any]],
    output_dir: Path,
    cases: list[str],
    modes: list[str],
    command: str,
) -> str:
    overall_rows = [aggregate_mode_rows(rows, mode) for mode in modes]
    lines = [
        "# Red-Blue Ablation Summary",
        "",
        "## Run Info",
        f"- date: {datetime.now().isoformat(timespec='seconds')}",
        f"- cases: {', '.join(cases)}",
        f"- modes: {', '.join(modes)}",
        f"- command: `{command}`",
        "",
        "## Overall Results",
        "| mode | avg unsupported_claim_rate | avg citation_coverage | active_search_count | verdict_changed_count | action_changed_count | latency_seconds | estimated_cost |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in overall_rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    row["mode"],
                    format_metric(row["avg_unsupported_claim_rate"]),
                    format_metric(row["avg_citation_coverage"]),
                    format_metric(row["active_search_count"]),
                    format_metric(row["verdict_changed_count"]),
                    format_metric(row["action_changed_count"]),
                    format_metric(row["avg_latency_seconds"]),
                    format_metric(row["avg_estimated_cost"]),
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## Case Results",
            "| case_id | mode | unsupported_claim_rate | citation_coverage | active_search_count | verdict_changed_count | action_changed_count |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["case_id"]),
                    str(row["mode"]),
                    format_metric(row.get("unsupported_claim_rate")),
                    format_metric(row.get("citation_coverage")),
                    format_metric(row.get("active_search_count")),
                    format_metric(row.get("verdict_changed_count")),
                    format_metric(row.get("action_changed_count")),
                ]
            )
            + " |"
        )

    standard_rows = [row for row in rows if row["mode"] == "standard" and row["status"] == "success"]
    active_search_triggered = any((row.get("active_search_count") or 0) > 0 for row in standard_rows)
    any_change = any(
        (row.get("verdict_changed_count") or 0) > 0 or (row.get("action_changed_count") or 0) > 0
        for row in standard_rows
    )
    lines.extend(
        [
            "",
            "## Key Findings",
            f"- standard active search triggered: {'yes' if active_search_triggered else 'no'}",
            f"- standard verdict/action changed relative to lite: {'yes' if any_change else 'no'}",
            f"- output directory: `{output_dir}`",
            "",
            "## Decision",
            f"- {'PASS' if active_search_triggered and any_change else 'FAIL'}",
            "- next step: compare lite vs standard deltas and decide whether broader real-report evaluation is warranted.",
        ]
    )
    return "\n".join(lines) + "\n"


async def run_case_mode(
    *,
    case_data: dict[str, Any],
    mode: str,
    run_dir: Path,
    search_provider_override: str | None = None,
) -> dict[str, Any]:
    case_id = case_data["case_id"]
    copy_case_inputs(case_data, run_dir)

    if mode == "no_red_blue":
        shutil.copy2(run_dir / "before_report.md", run_dir / "after_report.md")
        return default_row(case_id, mode, "success", run_dir)

    if mode == "standard_tavily" and case_data["search_provider"] != "tavily":
        (run_dir / "skip_reason.txt").write_text(
            "standard_tavily only runs on cases configured for Tavily.",
            encoding="utf-8",
        )
        return default_row(case_id, mode, "skipped", run_dir)

    search_provider = search_provider_override or case_data["search_provider"]
    if mode == "standard_tavily":
        search_provider = "tavily"

    config = build_verifier_config(
        mode=mode,
        run_dir=run_dir,
        search_provider=search_provider,
    )
    before_report = (run_dir / "before_report.md").read_text(encoding="utf-8")
    findings_path = run_dir / "final_report_input_findings.md"
    findings = findings_path.read_text(encoding="utf-8") if findings_path.exists() else None

    try:
        with patch(
            "open_deep_research.verifier.red_agent.build_chat_model",
            return_value=_DeterministicStructuredRedModel(),
        ), patch(
            "open_deep_research.verifier.red_agent.get_api_key_for_model",
            return_value="test-key",
        ):
            result = await run_red_blue_verifier(
                report=before_report,
                evidence_db_path=str(run_dir / "evidence.db"),
                final_report_input_findings=findings,
                config=config,
            )
        artifact_source = Path(result.artifact_dir)
        for item in artifact_source.iterdir():
            if item.name == "before_report.md" and (run_dir / "before_report.md").exists():
                continue
            destination = run_dir / item.name
            if item.is_file():
                shutil.copy2(item, destination)
        return summarize_verifier_artifacts(case_id, mode, run_dir)
    except Exception as exc:
        (run_dir / "run_error.txt").write_text(str(exc), encoding="utf-8")
        return default_row(case_id, mode, "failed", run_dir)


async def run_ablation(
    *,
    cases_dir: Path,
    output_dir: Path,
    modes: list[str],
    search_provider_override: str | None = None,
) -> dict[str, Any]:
    case_dirs = sorted(path for path in cases_dir.iterdir() if path.is_dir())
    cases = [load_case(case_dir) for case_dir in case_dirs]
    runs_dir = output_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    run_results: list[dict[str, Any]] = []
    audits_by_case_mode: dict[tuple[str, str], dict[str, Any] | None] = {}
    for case in cases:
        for mode in modes:
            run_dir = runs_dir / case["case_id"] / mode
            if run_dir.exists():
                shutil.rmtree(run_dir)
            row = await run_case_mode(
                case_data=case,
                mode=mode,
                run_dir=run_dir,
                search_provider_override=search_provider_override,
            )
            audit_path = run_dir / "red_blue_audit.json"
            audits_by_case_mode[(case["case_id"], mode)] = (
                read_json(audit_path) if audit_path.exists() else None
            )
            run_results.append(row)

    grouped_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in run_results:
        grouped_rows[str(row["case_id"])].append(row)

    for case_id, rows in grouped_rows.items():
        lite_audit = audits_by_case_mode.get((case_id, "lite"))
        for row in rows:
            if row["mode"] not in {"standard", "standard_tavily"}:
                continue
            compare_audit = audits_by_case_mode.get((case_id, str(row["mode"])))
            verdict_changed, action_changed = compute_change_counts(lite_audit, compare_audit)
            row["verdict_changed_count"] = verdict_changed
            row["action_changed_count"] = action_changed

    results_csv_path = output_dir / "results.csv"
    with results_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_FIELDS)
        writer.writeheader()
        for row in run_results:
            writer.writerow(csv_ready_row(row))

    results_json_payload = {
        "run_info": {
            "cases_dir": str(cases_dir),
            "output_dir": str(output_dir),
            "modes": modes,
            "search_provider_override": search_provider_override,
        },
        "results": run_results,
    }
    results_json_path = output_dir / "results.json"
    results_json_path.write_text(
        json.dumps(results_json_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    command = "uv run python scripts/run_red_blue_ablation.py"
    eval_summary = build_eval_summary(
        rows=run_results,
        output_dir=output_dir,
        cases=[case["case_id"] for case in cases],
        modes=modes,
        command=command,
    )
    eval_summary_path = output_dir / "eval_summary.md"
    eval_summary_path.write_text(eval_summary, encoding="utf-8")

    return {
        "run_info": results_json_payload["run_info"],
        "results": run_results,
        "results_csv": str(results_csv_path),
        "results_json": str(results_json_path),
        "eval_summary": str(eval_summary_path),
    }


async def main() -> None:
    load_dotenv(".env")
    args = parse_args()
    modes = parse_modes(args.modes)
    output_dir = Path(args.output_dir)
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = await run_ablation(
        cases_dir=Path(args.cases_dir),
        output_dir=output_dir,
        modes=modes,
        search_provider_override=args.search_provider,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
