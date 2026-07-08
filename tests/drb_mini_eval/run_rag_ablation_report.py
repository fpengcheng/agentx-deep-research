"""Generate a RAG ablation report from two completed eval artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from open_deep_research.eval import (
    build_rag_ablation_report,
    render_rag_ablation_markdown,
    write_rag_ablation_report,
)


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return payload


def _default_markdown_path(json_path: Path) -> Path:
    suffix = "".join(json_path.suffixes)
    if suffix:
        return Path(str(json_path)[: -len(suffix)] + ".md")
    return json_path.with_suffix(".md")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True, help="Path to baseline rag_metrics.json or eval_summary.json.")
    parser.add_argument("--candidate", required=True, help="Path to candidate rag_metrics.json or eval_summary.json.")
    parser.add_argument("--baseline-name", default="baseline")
    parser.add_argument("--candidate-name", default="candidate")
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-md")
    parser.add_argument("--regression-threshold", type=float, default=0.02)
    parser.add_argument("--improvement-threshold", type=float, default=0.02)
    args = parser.parse_args()

    output_json = Path(args.output_json)
    output_md = Path(args.output_md) if args.output_md else _default_markdown_path(output_json)
    report = build_rag_ablation_report(
        baseline_metrics=_load_json(Path(args.baseline)),
        candidate_metrics=_load_json(Path(args.candidate)),
        baseline_name=args.baseline_name,
        candidate_name=args.candidate_name,
        regression_threshold=args.regression_threshold,
        improvement_threshold=args.improvement_threshold,
    )
    write_rag_ablation_report(report=report, output_path=output_json)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_rag_ablation_markdown(report) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output_json": str(output_json),
                "output_md": str(output_md),
                "regression_count": len(report.regressions),
                "improvement_count": len(report.improvements),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
