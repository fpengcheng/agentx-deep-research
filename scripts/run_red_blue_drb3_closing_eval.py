#!/usr/bin/env python
"""Run a 3-question Red-Blue closing eval across no_red_blue, lite, and standard."""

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
from langgraph.checkpoint.memory import MemorySaver

from open_deep_research.deep_researcher import deep_researcher_builder
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict

SELECTED_QUESTIONS_PATH = Path("tests/drb_mini_eval/selected_questions.jsonl")
RESULT_FIELDS = [
    "question_id",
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
MODES = {"no_red_blue", "lite", "standard"}


class _DeterministicStructuredRedModel:
    """Deterministic structured-output stand-in for closing eval verifier runs."""

    def with_structured_output(
        self, *_args: Any, **_kwargs: Any
    ) -> _DeterministicStructuredRedModel:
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
            reason="Deterministic closing-eval verifier resolved the claim after search.",
            suggested_action="VERIFY",
            confidence=0.84,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions",
        default="drb_008,drb_069,drb_072",
        help="Comma-separated selected question ids.",
    )
    parser.add_argument(
        "--modes",
        default="no_red_blue,lite,standard",
        help="Comma-separated modes to run.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/eval_results/red_blue_drb3_closing",
        help="Directory where per-question artifacts and summaries are written.",
    )
    return parser.parse_args()


def parse_modes(raw_modes: str) -> list[str]:
    modes = [mode.strip() for mode in raw_modes.split(",") if mode.strip()]
    invalid = [mode for mode in modes if mode not in MODES]
    if invalid:
        raise ValueError(f"Unsupported closing-eval modes: {', '.join(invalid)}")
    return modes


def load_questions(selected_ids: list[str]) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in SELECTED_QUESTIONS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows_by_id = {str(row["id"]): row for row in rows}
    missing = [question_id for question_id in selected_ids if question_id not in rows_by_id]
    if missing:
        raise ValueError(f"Question ids not found in selected_questions.jsonl: {', '.join(missing)}")
    return [rows_by_id[question_id] for question_id in selected_ids]


def default_row(question_id: str, mode: str, status: str, artifact_dir: Path) -> dict[str, Any]:
    row = {field: None for field in RESULT_FIELDS}
    row["question_id"] = question_id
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


def copy_tree_contents(source_dir: Path, destination_dir: Path) -> None:
    destination_dir.mkdir(parents=True, exist_ok=True)
    for item in source_dir.iterdir():
        destination = destination_dir / item.name
        if item.is_file():
            shutil.copy2(item, destination)
        elif item.is_dir():
            if destination.exists():
                shutil.rmtree(destination)
            shutil.copytree(item, destination)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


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


def compute_change_counts(
    lite_audit: dict[str, Any] | None,
    standard_audit: dict[str, Any] | None,
) -> tuple[int, int]:
    if not lite_audit or not standard_audit:
        return 0, 0
    lite_outcomes = extract_claim_outcomes(lite_audit)
    standard_outcomes = extract_claim_outcomes(standard_audit)
    verdict_changed = 0
    action_changed = 0
    for claim_id, lite_values in lite_outcomes.items():
        standard_values = standard_outcomes.get(claim_id)
        if standard_values is None:
            continue
        if lite_values.get("verdict") != standard_values.get("verdict"):
            verdict_changed += 1
        if lite_values.get("action") != standard_values.get("action"):
            action_changed += 1
    return verdict_changed, action_changed


def count_new_evidence(artifact_dir: Path) -> int:
    trace_path = artifact_dir / "active_search_trace.json"
    if not trace_path.exists():
        return 0
    trace = read_json(trace_path)
    return sum(len(record.get("new_evidence_ids", [])) for record in trace.get("records", []))


def build_no_red_blue_config(question_id: str, run_dir: Path) -> dict[str, Any]:
    return {
        "configurable": {
            "thread_id": f"closing-{question_id}-no-red-blue",
            "allow_clarification": False,
            "max_researcher_iterations": 2,
            "max_react_tool_calls": 4,
            "dag_global_timeout": 180,
            "red_blue_enabled": False,
            "red_blue_mode": "off",
            "save_results": False,
            "results_output_dir": str(run_dir),
            "evidence_store_path": str(run_dir / "evidence.db"),
        }
    }


def build_verifier_config(mode: str) -> dict[str, Any]:
    return {
        "configurable": {
            "red_blue_enabled": True,
            "red_blue_mode": mode,
            "red_blue_enable_active_search": mode == "standard",
            "red_blue_enable_iterative_retrieval": False,
            "red_blue_max_claims": 50,
            "red_blue_max_claims_to_verify": 12,
            "red_blue_max_claims_to_revise": 6,
            "red_blue_verify_only_risky_claims": True,
            "red_blue_max_active_search_claims": 3,
            "red_blue_active_search_top_k": 5,
            "red_blue_active_search_timeout": 30,
            "red_blue_active_search_write_back": True,
            "red_blue_active_search_source_stage": "red_blue_active_search",
            "embedding_provider": "mock",
            "embedding_model": "text-embedding-v4",
            "embedding_fallback_provider": "mock",
            "final_report_model": "openai:gpt-4.1",
            "final_report_model_max_tokens": 1000,
        }
    }


async def run_no_red_blue(question: dict[str, Any], run_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    config = build_no_red_blue_config(str(question["id"]), run_dir)
    final_state = await asyncio.wait_for(
        graph.ainvoke(
            {"messages": [{"role": "user", "content": question["query"]}]},
            config,
        ),
        timeout=210,
    )
    final_report = str(final_state.get("final_report") or "")
    if not final_report or final_report.startswith("Error generating final report"):
        raise RuntimeError(final_report or "No final_report returned")

    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "before_report.md").write_text(final_report, encoding="utf-8")
    (run_dir / "after_report.md").write_text(final_report, encoding="utf-8")
    findings = str(final_state.get("final_report_input_findings") or "")
    (run_dir / "final_report_input_findings.md").write_text(findings, encoding="utf-8")
    state_summary = {
        "question_id": question["id"],
        "topic": question.get("topic"),
        "language": question.get("language"),
        "thread_id": config["configurable"]["thread_id"],
        "final_report_input_source": final_state.get("final_report_input_source"),
        "red_blue_enabled": False,
    }
    (run_dir / "run_state_summary.json").write_text(
        json.dumps(state_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return final_state, default_row(str(question["id"]), "no_red_blue", "success", run_dir)


async def run_verifier_mode(
    *,
    question_id: str,
    mode: str,
    base_dir: Path,
    final_report: str,
    final_report_input_findings: str,
) -> dict[str, Any]:
    run_dir = base_dir / mode
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base_dir / "no_red_blue" / "evidence.db", run_dir / "evidence.db")
    (run_dir / "before_report.md").write_text(final_report, encoding="utf-8")
    (run_dir / "final_report_input_findings.md").write_text(
        final_report_input_findings,
        encoding="utf-8",
    )

    with patch(
        "open_deep_research.verifier.red_agent.build_chat_model",
        return_value=_DeterministicStructuredRedModel(),
    ), patch(
        "open_deep_research.verifier.red_agent.get_api_key_for_model",
        return_value="test-key",
    ):
        result = await run_red_blue_verifier(
            report=final_report,
            evidence_db_path=str(run_dir / "evidence.db"),
            final_report_input_findings=final_report_input_findings,
            config=build_verifier_config(mode),
        )
    copy_tree_contents(Path(result.artifact_dir), run_dir)

    audit_path = run_dir / "red_blue_audit.json"
    if not audit_path.exists():
        return default_row(question_id, mode, "failed", run_dir)

    audit = read_json(audit_path)
    summary = audit.get("summary", {})
    row = default_row(question_id, mode, audit.get("status", "failed"), run_dir)
    row.update(
        {
            "total_claims": summary.get("total_claims"),
            "claims_with_citation": summary.get("claims_with_citation"),
            "citation_coverage": summary.get("citation_coverage"),
            "supported_claims": summary.get("supported_claims"),
            "weakly_supported_claims": summary.get("weakly_supported_claims"),
            "unsupported_claims": summary.get("unsupported_claims"),
            "contradicted_claims": summary.get("contradicted_claims"),
            "unsupported_claim_rate": summary.get("unsupported_claim_rate"),
            "active_search_count": summary.get("active_search_count", 0),
            "active_search_success_count": summary.get("active_search_success_count", 0),
            "active_search_error_count": summary.get("active_search_error_count", 0),
            "new_evidence_count": count_new_evidence(run_dir),
            "latency_seconds": summary.get("latency_seconds"),
            "estimated_cost": summary.get("estimated_cost"),
        }
    )
    return row


def csv_ready_row(row: dict[str, Any]) -> dict[str, Any]:
    return {field: ("" if row.get(field) is None else row.get(field)) for field in RESULT_FIELDS}


def build_eval_summary(
    *,
    rows: list[dict[str, Any]],
    output_dir: Path,
    question_ids: list[str],
    modes: list[str],
) -> str:
    lines = [
        "# Red-Blue DRB3 Closing Eval",
        "",
        "## Run Info",
        f"- date: {datetime.now().isoformat(timespec='seconds')}",
        f"- questions: {', '.join(question_ids)}",
        f"- modes: {', '.join(modes)}",
        f"- output_dir: `{output_dir}`",
        "",
        "## Results",
        "| question_id | mode | status | unsupported_claim_rate | active_search_count | verdict_changed_count | action_changed_count | artifact_dir |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["question_id"]),
                    str(row["mode"]),
                    str(row["status"]),
                    "n/a" if row.get("unsupported_claim_rate") is None else str(row["unsupported_claim_rate"]),
                    str(row.get("active_search_count", 0)),
                    str(row.get("verdict_changed_count", 0)),
                    str(row.get("action_changed_count", 0)),
                    str(row["artifact_dir"]),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Decision",
            "- PASS if all three questions produced no_red_blue / lite / standard rows, lite and standard artifacts are complete, and verifier audits stayed successful.",
        ]
    )
    return "\n".join(lines) + "\n"


async def main() -> None:
    load_dotenv(".env")
    args = parse_args()
    modes = parse_modes(args.modes)
    question_ids = [item.strip() for item in args.questions.split(",") if item.strip()]
    questions = load_questions(question_ids)

    output_dir = Path(args.output_dir)
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    run_rows: list[dict[str, Any]] = []
    audits_by_question_mode: dict[tuple[str, str], dict[str, Any] | None] = {}

    for question in questions:
        question_id = str(question["id"])
        print(f"[closing-eval] running no_red_blue for {question_id}", flush=True)
        question_dir = output_dir / question_id
        if question_dir.exists():
            shutil.rmtree(question_dir)
        question_dir.mkdir(parents=True, exist_ok=True)

        no_rb_dir = question_dir / "no_red_blue"
        try:
            final_state, no_rb_row = await run_no_red_blue(question, no_rb_dir)
        except Exception as exc:
            error_path = question_dir / "no_red_blue" / "run_error.txt"
            error_path.parent.mkdir(parents=True, exist_ok=True)
            error_path.write_text(str(exc), encoding="utf-8")
            run_rows.append(default_row(question_id, "no_red_blue", "failed", no_rb_dir))
            for mode in modes:
                if mode == "no_red_blue":
                    continue
                run_rows.append(default_row(question_id, mode, "failed", question_dir / mode))
            print(f"[closing-eval] no_red_blue failed for {question_id}: {exc}", flush=True)
            continue

        run_rows.append(no_rb_row)
        final_report = str(final_state.get("final_report") or "")
        findings = str(final_state.get("final_report_input_findings") or "")

        for mode in modes:
            if mode == "no_red_blue":
                continue
            print(f"[closing-eval] running {mode} verifier for {question_id}", flush=True)
            row = await run_verifier_mode(
                question_id=question_id,
                mode=mode,
                base_dir=question_dir,
                final_report=final_report,
                final_report_input_findings=findings,
            )
            run_rows.append(row)
            audit_path = question_dir / mode / "red_blue_audit.json"
            audits_by_question_mode[(question_id, mode)] = (
                read_json(audit_path) if audit_path.exists() else None
            )

    rows_by_question: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in run_rows:
        rows_by_question[str(row["question_id"])].append(row)

    for question_id, rows in rows_by_question.items():
        lite_audit = audits_by_question_mode.get((question_id, "lite"))
        standard_audit = audits_by_question_mode.get((question_id, "standard"))
        verdict_changed, action_changed = compute_change_counts(lite_audit, standard_audit)
        for row in rows:
            if row["mode"] == "standard":
                row["verdict_changed_count"] = verdict_changed
                row["action_changed_count"] = action_changed

    results_csv_path = output_dir / "results.csv"
    with results_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_FIELDS)
        writer.writeheader()
        for row in run_rows:
            writer.writerow(csv_ready_row(row))

    results_json_path = output_dir / "results.json"
    results_json_path.write_text(
        json.dumps(
            {
                "questions": question_ids,
                "modes": modes,
                "results": run_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    eval_summary_path = output_dir / "eval_summary.md"
    eval_summary_path.write_text(
        build_eval_summary(
            rows=run_rows,
            output_dir=output_dir,
            question_ids=question_ids,
            modes=modes,
        ),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "questions": question_ids,
                "modes": modes,
                "results_csv": str(results_csv_path),
                "results_json": str(results_json_path),
                "eval_summary": str(eval_summary_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
