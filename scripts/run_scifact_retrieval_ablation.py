"""Run local SciFact retrieval ablations over project ranking profiles."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from open_deep_research.eval.retrieval_metrics import (
    compute_candidate_contribution,
    compute_ranking_delta_summary,
    load_beir_qrels,
    load_rankings,
)

DEFAULT_PROFILES = [
    "fts_only",
    "dense_only",
    "hybrid_current",
    "bm25_embedding",
    "bm25_support_potential",
    "bm25_source_quality",
    "beir_bm25_strong",
    "beir_title_entity_boost",
    "hybrid_rrf_equal",
    "hybrid_rrf_bm25_boost",
    "hybrid_rrf_dense_boost",
    "hybrid_static_academic",
    "hybrid_web_research",
]

SCIFACT_ACCEPTANCE_THRESHOLDS = {
    "recall_at_20": 0.8191,
    "ndcg_at_10": 0.6632,
    "map_at_10": 0.6186,
    "mrr_at_10": 0.6277,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", default="data/eval/beir/scifact")
    parser.add_argument(
        "--db",
        help="Optional EvidenceStore DB path reused across profile runs.",
    )
    parser.add_argument("--split", default="test")
    parser.add_argument("--output-dir", default="data/eval/beir/scifact/ablation")
    parser.add_argument("--profiles", default=",".join(DEFAULT_PROFILES))
    parser.add_argument("--ranking-limit", type=int, default=20)
    parser.add_argument("--max-queries", type=int)
    parser.add_argument("--ks", default="5,10,20")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    profiles = [profile.strip() for profile in args.profiles.split(",") if profile.strip()]
    summaries = []
    rankings_by_profile = {}
    for profile in profiles:
        metrics_path = output_dir / f"{profile}_metrics.json"
        rankings_path = output_dir / f"{profile}_rankings.json"
        command = [
            sys.executable,
            "scripts/eval_beir_scifact_retrieval.py",
            "--dataset-dir",
            args.dataset_dir,
            "--split",
            args.split,
            "--ranking-limit",
            str(args.ranking_limit),
            "--ks",
            args.ks,
            "--ranking-profile",
            profile,
            "--output",
            str(metrics_path),
            "--rankings-output",
            str(rankings_path),
        ]
        if args.db:
            command.extend(["--db", args.db])
        if profile != "fts_only":
            command.append("--enable-hybrid")
        if args.max_queries:
            command.extend(["--max-queries", str(args.max_queries)])
        completed = subprocess.run(
            command,
            cwd=Path(__file__).resolve().parents[1],
            text=True,
            capture_output=True,
            check=True,
        )
        payload = json.loads(completed.stdout)
        rankings_by_profile[profile] = load_rankings(rankings_path)
        summaries.append(
            {
                "profile": profile,
                "metrics_path": str(metrics_path),
                "rankings_path": str(rankings_path),
                "metrics": payload["metrics"],
                "acceptance": _acceptance_status(
                    payload["metrics"],
                    thresholds=SCIFACT_ACCEPTANCE_THRESHOLDS,
                ),
            }
        )

    qrels = _limit_qrels(
        load_beir_qrels(Path(args.dataset_dir) / "qrels" / f"{args.split}.tsv"),
        args.max_queries,
    )
    comparisons = _build_profile_comparisons(
        profiles=summaries,
        rankings_by_profile=rankings_by_profile,
        qrels=qrels,
        k=_comparison_k(args.ks),
    )
    candidate_contribution = _build_candidate_contribution(
        rankings_by_profile=rankings_by_profile,
        qrels=qrels,
        k_values=_parse_k_values(args.ks),
    )
    summary = {
        "profiles": summaries,
        "baseline_profile": "fts_only" if "fts_only" in rankings_by_profile else None,
        "acceptance_thresholds": SCIFACT_ACCEPTANCE_THRESHOLDS,
        "profiles_meeting_acceptance": [
            item["profile"]
            for item in summaries
            if item["acceptance"]["meets_all_thresholds"]
        ],
        "recommended_default_profile": _recommended_default_profile(summaries),
        "best_profile_by_ndcg_at_10": _best_profile(
            summaries,
            metric_key="ndcg_at_10",
        ),
        "best_profile_by_recall_at_20": _best_profile(
            summaries,
            metric_key="recall_at_20",
        ),
        "profile_comparisons": comparisons,
        "candidate_contribution": candidate_contribution,
        "tuned_hybrid_exceeds_fts": any(
            comparison["candidate_exceeds_fts_on_primary_metrics"]
            for comparison in comparisons
        ),
        "max_queries": args.max_queries,
        "comparison_note": (
            "Smoke-run metrics use a limited qrels subset and should not be compared "
            "against full SciFact acceptance thresholds."
            if args.max_queries
            else "Full split metrics can be compared against SciFact acceptance thresholds."
        ),
        "interpretation": _interpret_ablation(comparisons),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    lines = ["# SciFact Retrieval Ablation", ""]
    for item in summaries:
        metrics = item["metrics"]
        lines.append(
            "| {profile} | R@20 {recall:.4f} | NDCG@10 {ndcg:.4f} | MAP@10 {mapv:.4f} | MRR@10 {mrr:.4f} | acceptance {acceptance} |".format(
                profile=item["profile"],
                recall=metrics.get("recall_at_20", 0.0),
                ndcg=metrics.get("ndcg_at_10", 0.0),
                mapv=metrics.get("map_at_10", 0.0),
                mrr=metrics.get("mrr_at_10", 0.0),
                acceptance=(
                    "pass"
                    if item["acceptance"]["meets_all_thresholds"]
                    else "fail"
                ),
            )
        )
    if comparisons:
        lines.extend(["", "## FTS Delta", ""])
        for item in comparisons:
            delta = item["ranking_delta"]
            lines.append(
                "- {profile}: fts_hit_hybrid_miss={miss}, hybrid_hit_fts_miss={hit}, avg_rank_delta={avg:.4f}, exceeds_fts={exceeds}".format(
                    profile=item["candidate_profile"],
                    miss=delta["fts_hit_hybrid_miss_count"],
                    hit=delta["hybrid_hit_fts_miss_count"],
                    avg=delta["avg_rank_delta_when_both_hit"],
                    exceeds=item["candidate_exceeds_fts_on_primary_metrics"],
                )
            )
        lines.extend(["", f"Interpretation: {summary['interpretation']}"])
    if candidate_contribution:
        lines.extend(["", "## Candidate Contribution", ""])
        for k, stats in candidate_contribution["by_k"].items():
            lines.append(
                "- @{k}: bm25_unique_gold_queries={bm25_unique}, dense_unique_gold_queries={dense_unique}, both_gold_hit_queries={both}, dense_unique_recall_gain={gain:.4f}".format(
                    k=k,
                    bm25_unique=stats["bm25_unique_gold_queries"],
                    dense_unique=stats["dense_unique_gold_queries"],
                    both=stats["both_gold_hit_queries"],
                    gain=stats["dense_unique_recall_gain"],
                )
            )
    (output_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


def _build_profile_comparisons(
    *,
    profiles: list[dict],
    rankings_by_profile: dict[str, dict[str, list[str]]],
    qrels: dict[str, dict[str, float]],
    k: int,
) -> list[dict]:
    baseline_rankings = rankings_by_profile.get("fts_only")
    baseline = next((item for item in profiles if item["profile"] == "fts_only"), None)
    if baseline_rankings is None or baseline is None:
        return []
    comparisons: list[dict] = []
    baseline_metrics = baseline["metrics"]
    for item in profiles:
        profile = item["profile"]
        if profile == "fts_only":
            continue
        ranking_delta = compute_ranking_delta_summary(
            qrels=qrels,
            baseline_rankings=baseline_rankings,
            candidate_rankings=rankings_by_profile.get(profile, {}),
            k=k,
        )
        metric_delta = _metric_delta(
            baseline_metrics=baseline_metrics,
            candidate_metrics=item["metrics"],
            metric_keys=["recall_at_20", "ndcg_at_10", "map_at_10", "mrr_at_10"],
        )
        comparisons.append(
            {
                "baseline_profile": "fts_only",
                "candidate_profile": profile,
                "comparison_k": k,
                "metric_delta_vs_fts": metric_delta,
                "ranking_delta": ranking_delta,
                "candidate_exceeds_fts_on_primary_metrics": any(
                    value > 0 for value in metric_delta.values()
                ),
            }
        )
    return comparisons


def _build_candidate_contribution(
    *,
    rankings_by_profile: dict[str, dict[str, list[str]]],
    qrels: dict[str, dict[str, float]],
    k_values: list[int],
) -> dict | None:
    bm25_rankings = rankings_by_profile.get("fts_only")
    dense_rankings = rankings_by_profile.get("dense_only")
    if bm25_rankings is None or dense_rankings is None:
        return None
    hybrid_rankings_by_profile = {
        profile: rankings
        for profile, rankings in rankings_by_profile.items()
        if profile not in {"fts_only", "dense_only"}
    }
    return compute_candidate_contribution(
        qrels=qrels,
        bm25_rankings=bm25_rankings,
        dense_rankings=dense_rankings,
        hybrid_rankings_by_profile=hybrid_rankings_by_profile,
        k_values=k_values,
    )


def _metric_delta(
    *,
    baseline_metrics: dict[str, float],
    candidate_metrics: dict[str, float],
    metric_keys: list[str],
) -> dict[str, float]:
    return {
        key: float(candidate_metrics.get(key) or 0.0)
        - float(baseline_metrics.get(key) or 0.0)
        for key in metric_keys
    }


def _best_profile(
    profiles: list[dict],
    *,
    metric_key: str,
) -> str | None:
    if not profiles:
        return None
    return max(
        profiles,
        key=lambda item: float(item.get("metrics", {}).get(metric_key) or 0.0),
    )["profile"]


def _acceptance_status(
    metrics: dict[str, float],
    *,
    thresholds: dict[str, float],
) -> dict[str, object]:
    deltas = {
        key: float(metrics.get(key) or 0.0) - threshold
        for key, threshold in thresholds.items()
    }
    return {
        "thresholds": dict(thresholds),
        "metric_delta_vs_threshold": deltas,
        "failed_metrics": [
            key for key, delta in deltas.items() if delta < 0
        ],
        "meets_all_thresholds": all(delta >= 0 for delta in deltas.values()),
    }


def _recommended_default_profile(profiles: list[dict]) -> str | None:
    accepted = [
        item for item in profiles if item["acceptance"]["meets_all_thresholds"]
    ]
    if not accepted:
        return "fts_only" if any(item["profile"] == "fts_only" for item in profiles) else None
    return max(
        accepted,
        key=lambda item: (
            float(item.get("metrics", {}).get("ndcg_at_10") or 0.0),
            float(item.get("metrics", {}).get("recall_at_20") or 0.0),
        ),
    )["profile"]


def _comparison_k(raw_ks: str) -> int:
    values = [int(part.strip()) for part in raw_ks.split(",") if part.strip()]
    return 10 if 10 in values else max(values or [10])


def _parse_k_values(raw_ks: str) -> list[int]:
    return sorted({int(part.strip()) for part in raw_ks.split(",") if part.strip()})


def _limit_qrels(
    qrels: dict[str, dict[str, float]],
    max_queries: int | None,
) -> dict[str, dict[str, float]]:
    if max_queries is None:
        return qrels
    return dict(list(qrels.items())[:max_queries])


def _interpret_ablation(comparisons: list[dict]) -> str:
    if not comparisons:
        return "No fts_only baseline was available for profile delta analysis."
    if any(item["candidate_exceeds_fts_on_primary_metrics"] for item in comparisons):
        return "At least one tuned hybrid profile exceeds FTS on a primary metric."
    worst = max(
        comparisons,
        key=lambda item: item["ranking_delta"]["fts_hit_hybrid_miss_count"],
    )
    return (
        "No hybrid profile exceeded FTS on primary metrics; inspect "
        f"{worst['candidate_profile']} for hybrid drops where FTS hit but hybrid missed."
    )


if __name__ == "__main__":
    main()
