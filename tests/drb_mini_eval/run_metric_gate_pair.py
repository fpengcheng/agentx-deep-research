"""Run baseline and AgentX v2 mini-evals, then evaluate the metric gate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    DEFAULT_BASE_DIR,
    build_agent_output_gate,
    run_agent_for_subset,
    run_official_evaluation,
    sanitize_name,
    write_metric_acceptance_report,
)

CONFIG_DIR = Path(__file__).resolve().parent / "configs"


def _summary_path(base_dir: Path, experiment_name: str) -> Path:
    return base_dir / sanitize_name(experiment_name) / "reports" / "eval_summary.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_failed_gate_with_errors(
    *,
    baseline_summary_path: Path,
    candidate_summary_path: Path,
    gate_output: Path,
    official_eval_errors: dict[str, str],
) -> dict:
    report = write_metric_acceptance_report(
        baseline_summary_path=baseline_summary_path,
        candidate_summary_path=candidate_summary_path,
        output_path=gate_output,
    )
    report["status"] = "failed"
    report["official_eval_errors"] = official_eval_errors
    gate_output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-prefix", required=True)
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR))
    parser.add_argument(
        "--baseline-config",
        default=str(CONFIG_DIR / "baseline_controlled.json"),
    )
    parser.add_argument(
        "--candidate-config",
        default=str(CONFIG_DIR / "agentx_v2_controlled.json"),
    )
    parser.add_argument("--mode", default="race", choices=["race", "fact", "all"])
    parser.add_argument("--max-workers", type=int, default=5)
    parser.add_argument("--agent-timeout-seconds", type=int)
    parser.add_argument(
        "--resume-agent",
        action="store_true",
        help="Reuse successful baseline/candidate agent rows and retry only missing or failed questions.",
    )
    parser.add_argument("--no-force", action="store_true")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned experiments without running agent or official eval stages.",
    )
    args = parser.parse_args()

    base_dir = Path(args.output_dir)
    baseline_experiment = f"{args.experiment_prefix}-baseline"
    candidate_experiment = f"{args.experiment_prefix}-agentx-v2"
    baseline_model = sanitize_name(baseline_experiment)
    candidate_model = sanitize_name(candidate_experiment)
    gate_output = (
        base_dir
        / sanitize_name(candidate_experiment)
        / "reports"
        / "metric_acceptance_report.json"
    )
    plan = {
        "baseline_experiment": baseline_experiment,
        "candidate_experiment": candidate_experiment,
        "baseline_config": str(Path(args.baseline_config)),
        "candidate_config": str(Path(args.candidate_config)),
        "mode": args.mode,
        "agent_timeout_seconds": args.agent_timeout_seconds,
        "resume_agent": args.resume_agent,
        "gate_output": str(gate_output),
        "dry_run": args.dry_run,
    }
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return

    run_agent_for_subset(
        base_dir,
        baseline_experiment,
        Path(args.baseline_config),
        agent_timeout_seconds=args.agent_timeout_seconds,
        resume_agent=args.resume_agent,
    )
    run_agent_for_subset(
        base_dir,
        candidate_experiment,
        Path(args.candidate_config),
        agent_timeout_seconds=args.agent_timeout_seconds,
        resume_agent=args.resume_agent,
    )

    baseline_summary_path = _summary_path(base_dir, baseline_experiment)
    candidate_summary_path = _summary_path(base_dir, candidate_experiment)
    preflight = {
        "baseline": build_agent_output_gate(
            _load_json(baseline_summary_path),
            require_source_constraints=False,
        ),
        "candidate": build_agent_output_gate(_load_json(candidate_summary_path)),
    }
    preflight_output = (
        base_dir
        / sanitize_name(candidate_experiment)
        / "reports"
        / "agent_output_gate_report.json"
    )
    preflight_output.parent.mkdir(parents=True, exist_ok=True)
    preflight_output.write_text(
        json.dumps(preflight, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if any(report["status"] != "passed" for report in preflight.values()):
        gate_report = write_metric_acceptance_report(
            baseline_summary_path=baseline_summary_path,
            candidate_summary_path=candidate_summary_path,
            output_path=gate_output,
        )
        print(
            json.dumps(
                {"plan": plan, "preflight": preflight, "report": gate_report},
                ensure_ascii=False,
                indent=2,
            )
        )
        raise SystemExit(1)

    official_eval_errors: dict[str, str] = {}
    try:
        run_official_evaluation(
            base_dir,
            baseline_experiment,
            baseline_model,
            mode=args.mode,
            max_workers=args.max_workers,
            force=not args.no_force,
        )
    except Exception as exc:
        official_eval_errors["baseline"] = str(exc)
    try:
        run_official_evaluation(
            base_dir,
            candidate_experiment,
            candidate_model,
            mode=args.mode,
            max_workers=args.max_workers,
            force=not args.no_force,
        )
    except Exception as exc:
        official_eval_errors["candidate"] = str(exc)

    if official_eval_errors:
        report = _write_failed_gate_with_errors(
            baseline_summary_path=baseline_summary_path,
            candidate_summary_path=candidate_summary_path,
            gate_output=gate_output,
            official_eval_errors=official_eval_errors,
        )
        print(
            json.dumps(
                {
                    "plan": plan,
                    "preflight": preflight,
                    "official_eval_errors": official_eval_errors,
                    "report": report,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise SystemExit(1)

    report = write_metric_acceptance_report(
        baseline_summary_path=baseline_summary_path,
        candidate_summary_path=candidate_summary_path,
        output_path=gate_output,
    )
    print(
        json.dumps(
            {"plan": plan, "preflight": preflight, "report": report},
            ensure_ascii=False,
            indent=2,
        )
    )
    if report["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
