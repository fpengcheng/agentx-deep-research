"""Run DRB-mini Evaluation v2 ablation profiles."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from ablation import (  # noqa: E402
    FEATURE_PROFILES,
    SOURCE_FAMILY_PROFILES,
    VERIFIER_PROFILES,
    build_ablation_config,
)
from common import DEFAULT_BASE_DIR, run_full_mini_eval, sanitize_name  # noqa: E402


def _split_csv(value: str, allowed: set[str]) -> list[str]:
    selected = [item.strip() for item in value.split(",") if item.strip()]
    unknown = [item for item in selected if item not in allowed]
    if unknown:
        raise ValueError(f"Unknown profile(s): {', '.join(unknown)}")
    return selected


def _merge_ablation_csvs(base_dir: Path, experiment_names: list[str], output_path: Path) -> None:
    rows: list[dict[str, str]] = []
    fieldnames: list[str] = []
    for experiment_name in experiment_names:
        csv_path = (
            base_dir
            / sanitize_name(experiment_name)
            / "reports"
            / "ablation_results.csv"
        )
        if not csv_path.exists():
            continue
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows.append(dict(row))
                for key in row:
                    if key not in fieldnames:
                        fieldnames.append(key)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-prefix", required=True)
    parser.add_argument("--output-dir", default=str(DEFAULT_BASE_DIR))
    parser.add_argument("--mode", default="race", choices=["race", "fact", "all"])
    parser.add_argument("--max-workers", type=int, default=5)
    parser.add_argument("--features", default="A6")
    parser.add_argument("--source-families", default="web_memory")
    parser.add_argument("--verifiers", default="no_red_blue,lite,standard,full")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--agent-timeout-seconds",
        type=int,
        help="Optional per-question timeout for each ablation agent run.",
    )
    parser.add_argument(
        "--resume-agent",
        action="store_true",
        help="Reuse successful agent rows in each ablation experiment and retry missing or failed questions.",
    )
    args = parser.parse_args()

    base_dir = Path(args.output_dir)
    config_dir = base_dir / sanitize_name(args.experiment_prefix) / "_ablation_configs"
    features = _split_csv(args.features, set(FEATURE_PROFILES))
    source_profiles = _split_csv(args.source_families, set(SOURCE_FAMILY_PROFILES))
    verifier_profiles = _split_csv(args.verifiers, set(VERIFIER_PROFILES))
    experiment_names: list[str] = []

    for feature in features:
        for source_profile in source_profiles:
            for verifier in verifier_profiles:
                experiment_name = f"{args.experiment_prefix}-{feature}-{source_profile}-{verifier}"
                experiment_names.append(experiment_name)
                config = build_ablation_config(
                    feature_profile=feature,
                    source_family_profile=source_profile,
                    verifier_profile=verifier,
                )
                config_path = config_dir / f"{sanitize_name(experiment_name)}.json"
                config_path.parent.mkdir(parents=True, exist_ok=True)
                config_path.write_text(
                    json.dumps(config, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                if not args.dry_run:
                    run_full_mini_eval(
                        base_dir,
                        experiment_name,
                        sanitize_name(experiment_name),
                        config_file=config_path,
                        mode=args.mode,
                        max_workers=args.max_workers,
                        agent_timeout_seconds=args.agent_timeout_seconds,
                        resume_agent=args.resume_agent,
                    )

    merged_csv = base_dir / sanitize_name(args.experiment_prefix) / "ablation_results.csv"
    if not args.dry_run:
        _merge_ablation_csvs(base_dir, experiment_names, merged_csv)
    print(
        {
            "experiments": experiment_names,
            "config_dir": str(config_dir),
            "ablation_results_csv": str(merged_csv),
            "dry_run": args.dry_run,
        }
    )


if __name__ == "__main__":
    main()
