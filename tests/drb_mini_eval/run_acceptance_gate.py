"""Evaluate the AgentX v2 metric acceptance gate from two eval summaries."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from common import write_metric_acceptance_report  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-summary", required=True)
    parser.add_argument("--candidate-summary", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    report = write_metric_acceptance_report(
        baseline_summary_path=Path(args.baseline_summary),
        candidate_summary_path=Path(args.candidate_summary),
        output_path=Path(args.output),
    )
    print(report)
    if report["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
