"""Build a 3-question official DRB subset for local mini-evaluation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import DEFAULT_BASE_DIR, build_official_subset  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-name", required=True, help="Experiment name used to create the subset workspace.")
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR), help="Base output directory for mini-eval artifacts.")
    args = parser.parse_args()

    paths = build_official_subset(Path(args.output_dir), args.experiment_name)
    print(paths["subset_dir"] / "query.jsonl")


if __name__ == "__main__":
    main()
