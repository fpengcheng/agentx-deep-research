"""Convert local run results into official DRB raw_data format."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import DEFAULT_BASE_DIR, export_raw_data, sanitize_name  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-name", required=True, help="Experiment name used for run output directories.")
    parser.add_argument("--model-name", help="Official raw_data model file stem. Defaults to sanitized experiment name.")
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR), help="Base output directory for mini-eval artifacts.")
    args = parser.parse_args()

    model_name = args.model_name or sanitize_name(args.experiment_name)
    paths = export_raw_data(Path(args.output_dir), args.experiment_name, model_name)
    print(paths)


if __name__ == "__main__":
    main()
