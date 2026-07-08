"""Run the full official DRB mini-eval pipeline for 3 fixed questions."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import DEFAULT_BASE_DIR, run_full_mini_eval, sanitize_name  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-name", required=True, help="Experiment name used for all mini-eval artifacts.")
    parser.add_argument("--model-name", help="Official raw_data model file stem. Defaults to sanitized experiment name.")
    parser.add_argument("--config-file", help="Optional JSON file with config['configurable'] overrides for the agent run.")
    parser.add_argument("--mode", default="all", choices=["race", "fact", "all"], help="Which official evaluation stages to run.")
    parser.add_argument("--max-workers", type=int, default=5, help="Max worker count for official DRB scripts.")
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR), help="Base output directory for mini-eval artifacts.")
    parser.add_argument("--no-force", action="store_true", help="Do not force overwrite of previous official evaluation outputs.")
    parser.add_argument(
        "--agent-timeout-seconds",
        type=int,
        help="Optional per-question timeout for the agent run stage.",
    )
    parser.add_argument(
        "--resume-agent",
        action="store_true",
        help="Reuse successful agent rows from a previous run and retry missing or failed questions.",
    )
    args = parser.parse_args()

    model_name = args.model_name or sanitize_name(args.experiment_name)
    summary = run_full_mini_eval(
        Path(args.output_dir),
        args.experiment_name,
        model_name,
        config_file=Path(args.config_file) if args.config_file else None,
        mode=args.mode,
        max_workers=args.max_workers,
        force=not args.no_force,
        agent_timeout_seconds=args.agent_timeout_seconds,
        resume_agent=args.resume_agent,
    )
    print(summary)


if __name__ == "__main__":
    main()
