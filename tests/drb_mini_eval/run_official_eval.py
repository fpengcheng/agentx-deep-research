"""Run official DRB RACE/FACT evaluation on the 3-question subset."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import DEFAULT_BASE_DIR, run_official_evaluation, sanitize_name  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-name", required=True, help="Experiment name used for output directories.")
    parser.add_argument("--model-name", help="Official raw_data model file stem. Defaults to sanitized experiment name.")
    parser.add_argument("--mode", default="all", choices=["race", "fact", "all"], help="Which official evaluation stages to run.")
    parser.add_argument("--max-workers", type=int, default=5, help="Max worker count for official DRB scripts.")
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR), help="Base output directory for mini-eval artifacts.")
    parser.add_argument("--no-force", action="store_true", help="Do not force overwrite of previous official evaluation outputs.")
    args = parser.parse_args()

    model_name = args.model_name or sanitize_name(args.experiment_name)
    summary = run_official_evaluation(
        Path(args.output_dir),
        args.experiment_name,
        model_name,
        mode=args.mode,
        max_workers=args.max_workers,
        force=not args.no_force,
    )
    print(summary)


if __name__ == "__main__":
    main()
