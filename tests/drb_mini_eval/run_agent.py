"""Run open_deep_research on the fixed 3-question DRB subset."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import DEFAULT_BASE_DIR, run_agent_for_subset  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-name", required=True, help="Experiment name used for run output directories.")
    parser.add_argument("--config-file", help="Optional JSON file with config['configurable'] overrides for the agent run.")
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR), help="Base output directory for mini-eval artifacts.")
    parser.add_argument(
        "--agent-timeout-seconds",
        type=int,
        help="Optional per-question timeout. Timed-out questions are written as failed rows.",
    )
    parser.add_argument(
        "--resume-agent",
        action="store_true",
        help="Reuse successful rows from a previous results.jsonl and retry only missing or failed questions.",
    )
    parser.add_argument(
        "--question-id",
        action="append",
        dest="question_ids",
        help=(
            "Run only one fixed mini-eval question id such as drb_072. "
            "Can be passed multiple times. Omit for the full fixed subset."
        ),
    )
    args = parser.parse_args()

    result = run_agent_for_subset(
        Path(args.output_dir),
        args.experiment_name,
        Path(args.config_file) if args.config_file else None,
        agent_timeout_seconds=args.agent_timeout_seconds,
        resume_agent=args.resume_agent,
        question_ids=args.question_ids,
    )
    print(result["summary"])


if __name__ == "__main__":
    main()
