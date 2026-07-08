"""Analyze BM25 + Dense candidate recall ceiling for SciFact.

Computes the union pool recall and unique gold contributions when merging
top-K BM25 (FTS) and top-K dense rankings. This answers:
  - What is the max recall achievable from each single source?
  - How much additional gold does dense bring that BM25 misses?
  - What is the recall ceiling of the merged candidate pool?
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_rankings(path: Path) -> dict[str, list[str]]:
    """Load a rankings JSON file produced by eval_beir_scifact_retrieval.py."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    rankings = raw.get("rankings") or raw
    return {str(k): [str(d) for d in v] for k, v in rankings.items()}


def load_qrels(path: Path) -> dict[str, set[str]]:
    """Load BEIR-style TSV qrels, returning query_id -> set of relevant doc_ids."""
    qrels: dict[str, set[str]] = {}
    with open(path) as fh:
        for idx, line in enumerate(fh):
            if idx == 0 and line.strip().startswith("query-id"):
                continue
            part = line.strip().split("\t")
            if len(part) < 3:
                continue
            qid, doc_id, score = part[0], part[1], part[2]
            if float(score) <= 0:
                continue
            qrels.setdefault(str(qid), set()).add(str(doc_id))
    return qrels


def _gold_hits(ranked_docs: list[str], gold_docs: set[str]) -> set[str]:
    return {doc_id for doc_id in ranked_docs if doc_id in gold_docs}


def compute_pool_metrics(
    *,
    qrels: dict[str, set[str]],
    bm25_rankings: dict[str, list[str]],
    dense_rankings: dict[str, list[str]],
    k_values: list[int],
    max_examples: int = 25,
) -> dict[str, Any]:
    """Compute candidate pool ceiling metrics across cutoffs.

    Returns per-cutoff stats and per-query detailed breakdown.
    """
    common_queries = sorted(
        set(qrels) & set(bm25_rankings) & set(dense_rankings)
    )

    per_query: dict[str, dict[int, dict[str, Any]]] = {}
    by_k: dict[int, dict[str, Any]] = {}
    total_gold = sum(len(qrels.get(qid, set())) for qid in common_queries)

    for k in sorted(k_values):
        stats: dict[str, Any] = {
            "k": k,
            "query_count": len(common_queries),
            "total_gold_docs": total_gold,
            "bm25_recall": 0.0,
            "dense_recall": 0.0,
            "union_recall": 0.0,
            "bm25_gold_hit_count": 0,
            "dense_gold_hit_count": 0,
            "union_gold_hit_count": 0,
            "bm25_unique_gold_hit_count": 0,
            "dense_unique_gold_hit_count": 0,
            "shared_gold_hit_count": 0,
            "bm25_gold_hit_queries": 0,
            "dense_gold_hit_queries": 0,
            "union_gold_hit_queries": 0,
            "bm25_unique_gold_queries": 0,
            "dense_unique_gold_queries": 0,
            "both_hit_queries": 0,
            "neither_hit_queries": 0,
            "dense_recall_gain_abs": 0.0,
            "dense_recall_gain_pct": 0.0,
            "queries_with_full_recall_bm25": 0,
            "queries_with_full_recall_dense": 0,
            "queries_with_full_recall_union": 0,
            "examples_bm25_only": [],
            "examples_dense_only": [],
            "examples_neither": [],
        }
        for qid in common_queries:
            gold = qrels.get(qid, set())
            if not gold:
                continue
            bm25 = bm25_rankings.get(qid, [])[:k]
            dense = dense_rankings.get(qid, [])[:k]
            bm25_hits = _gold_hits(bm25, gold)
            dense_hits = _gold_hits(dense, gold)
            union_hits = bm25_hits | dense_hits

            stats["bm25_gold_hit_count"] += len(bm25_hits)
            stats["dense_gold_hit_count"] += len(dense_hits)
            stats["union_gold_hit_count"] += len(union_hits)
            bm25_unique = bm25_hits - dense_hits
            dense_unique = dense_hits - bm25_hits
            stats["bm25_unique_gold_hit_count"] += len(bm25_unique)
            stats["dense_unique_gold_hit_count"] += len(dense_unique)
            stats["shared_gold_hit_count"] += len(bm25_hits & dense_hits)

            if bm25_hits:
                stats["bm25_gold_hit_queries"] += 1
            if dense_hits:
                stats["dense_gold_hit_queries"] += 1
            if union_hits:
                stats["union_gold_hit_queries"] += 1
            if bm25_hits and dense_hits:
                stats["both_hit_queries"] += 1
            if bm25_unique:
                stats["bm25_unique_gold_queries"] += 1
            if dense_unique:
                stats["dense_unique_gold_queries"] += 1
            if not union_hits:
                stats["neither_hit_queries"] += 1

            if len(bm25_hits) == len(gold):
                stats["queries_with_full_recall_bm25"] += 1
            if len(dense_hits) == len(gold):
                stats["queries_with_full_recall_dense"] += 1
            if len(union_hits) == len(gold):
                stats["queries_with_full_recall_union"] += 1

            per_query.setdefault(qid, {})[k] = {
                "gold_count": len(gold),
                "bm25_hit_count": len(bm25_hits),
                "dense_hit_count": len(dense_hits),
                "union_hit_count": len(union_hits),
                "bm25_recall": len(bm25_hits) / max(len(gold), 1),
                "dense_recall": len(dense_hits) / max(len(gold), 1),
                "union_recall": len(union_hits) / max(len(gold), 1),
            }

            if (
                len(stats["examples_bm25_only"]) < max_examples
                and bm25_unique
                and not dense_hits
            ):
                stats["examples_bm25_only"].append(
                    {
                        "query_id": qid,
                        "gold_docs": sorted(gold),
                        "bm25_hits": sorted(bm25_hits),
                        "dense_hits": [],
                    }
                )
            if (
                len(stats["examples_dense_only"]) < max_examples
                and dense_unique
                and not bm25_hits
            ):
                stats["examples_dense_only"].append(
                    {
                        "query_id": qid,
                        "gold_docs": sorted(gold),
                        "bm25_hits": [],
                        "dense_hits": sorted(dense_hits),
                    }
                )
            if (
                len(stats["examples_neither"]) < max_examples
                and not union_hits
            ):
                stats["examples_neither"].append(
                    {
                        "query_id": qid,
                        "gold_docs": sorted(gold),
                        "bm25_top5": bm25[:5],
                        "dense_top5": dense[:5],
                    }
                )

        stats["bm25_recall"] = (
            stats["bm25_gold_hit_count"] / max(total_gold, 1)
        )
        stats["dense_recall"] = (
            stats["dense_gold_hit_count"] / max(total_gold, 1)
        )
        stats["union_recall"] = (
            stats["union_gold_hit_count"] / max(total_gold, 1)
        )
        stats["dense_recall_gain_abs"] = (
            stats["union_recall"] - stats["bm25_recall"]
        )
        stats["dense_recall_gain_pct"] = (
            (stats["dense_recall_gain_abs"] / max(stats["bm25_recall"], 1e-9)) * 100
        )
        stats["bm25_recall_pct_queries"] = (
            stats["bm25_gold_hit_queries"] / max(len(common_queries), 1) * 100
        )
        stats["dense_recall_pct_queries"] = (
            stats["dense_gold_hit_queries"] / max(len(common_queries), 1) * 100
        )
        stats["union_recall_pct_queries"] = (
            stats["union_gold_hit_queries"] / max(len(common_queries), 1) * 100
        )
        by_k[k] = stats

    return {
        "by_cutoff": by_k,
        "per_query": per_query,
        "summary": _build_summary(by_k, common_queries),
    }


def _build_summary(
    by_k: dict[int, dict[str, Any]],
    common_queries: list[str],
) -> dict[str, Any]:
    best_k = max(by_k)
    best = by_k[best_k]
    return {
        "total_queries": len(common_queries),
        "total_gold_docs": best["total_gold_docs"],
        "recall_ceiling_abs": best["union_recall"],
        "bm25_alone_recall": best["bm25_recall"],
        "dense_alone_recall": best["dense_recall"],
        "recall_gap_from_ceiling_bm25": round(
            best["union_recall"] - best["bm25_recall"], 4
        ),
        "recall_gap_from_ceiling_dense": round(
            best["union_recall"] - best["dense_recall"], 4
        ),
        "queries_missed_by_both": best["neither_hit_queries"],
        "verdict": (
            "dense adds meaningful recall beyond BM25"
            if (best["union_recall"] - best["bm25_recall"]) > 0.02
            else "minimal recall gain from dense"
        ),
    }


def format_summary_markdown(result: dict[str, Any]) -> str:
    """Render the analysis as a markdown table."""
    lines = [
        "# Candidate Recall Ceiling Analysis",
        "",
        "## Recall at Each Cutoff",
        "",
        "| k | BM25 Recall | Dense Recall | Union Recall | BM25 Δ→Union | Dense Δ→Union | BM25 Unique Q | Dense Unique Q | Both Q | Neither Q |",
        "|---|------------|-------------|-------------|-------------|-------------|--------------|--------------|--------|----------|",
    ]
    for k in sorted(result["by_cutoff"]):
        s = result["by_cutoff"][k]
        lines.append(
            f"| {k} | {s['bm25_recall']:.4f} | {s['dense_recall']:.4f} "
            f"| {s['union_recall']:.4f} "
            f"| +{s['dense_recall_gain_abs']:.4f} (+{s['dense_recall_gain_pct']:.1f}%) "
            f"| {s['union_recall'] - s['dense_recall']:.4f} "
            f"| {s['bm25_unique_gold_queries']} | {s['dense_unique_gold_queries']} "
            f"| {s['both_hit_queries']} | {s['neither_hit_queries']} |"
        )

    s = result["summary"]
    lines.extend([
        "",
        "## Recall Ceiling Summary",
        "",
        f"- **BM25 alone recall (top-100):** {s['bm25_alone_recall']:.4f}",
        f"- **Dense alone recall (top-100):** {s['dense_alone_recall']:.4f}",
        f"- **Union recall ceiling (top-200):** {s['recall_ceiling_abs']:.4f}",
        f"- **Recall gap from ceiling (BM25):** {s['recall_gap_from_ceiling_bm25']:.4f}",
        f"- **Recall gap from ceiling (Dense):** {s['recall_gap_from_ceiling_dense']:.4f}",
        f"- **Queries missed by both sources:** {s['queries_missed_by_both']} / {s['total_queries']}",
        "",
        f"**Verdict:** {s['verdict']}",
    ])

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        default="data/eval/beir/scifact",
        help="Path to BEIR SciFact dataset directory.",
    )
    parser.add_argument(
        "--bm25-rankings",
        default="data/eval/beir/scifact/candidate_ceiling/fts_only_top100_rankings.json",
        help="Path to BM25/FTS top-100 rankings JSON.",
    )
    parser.add_argument(
        "--dense-rankings",
        default="data/eval/beir/scifact/candidate_ceiling/dense_only_top100_rankings.json",
        help="Path to dense top-100 rankings JSON.",
    )
    parser.add_argument(
        "--split",
        default="test",
        help="Qrels split name.",
    )
    parser.add_argument(
        "--ks",
        default="10,20,50,100",
        help="Comma-separated cutoff values.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/eval/beir/scifact/candidate_ceiling",
        help="Directory for output artifacts.",
    )
    args = parser.parse_args()

    dataset_dir = Path(args.dataset_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    qrels_path = dataset_dir / "qrels" / f"{args.split}.tsv"
    if not qrels_path.exists():
        print(f"Qrels not found: {qrels_path}", file=__import__("sys").stderr)
        return

    qrels = load_qrels(qrels_path)
    bm25_rankings = load_rankings(Path(args.bm25_rankings))
    dense_rankings = load_rankings(Path(args.dense_rankings))

    k_values = [int(k.strip()) for k in args.ks.split(",") if k.strip()]
    result = compute_pool_metrics(
        qrels=qrels,
        bm25_rankings=bm25_rankings,
        dense_rankings=dense_rankings,
        k_values=k_values,
    )

    summary_path = output_dir / "candidate_ceiling_summary.json"
    summary_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(f"Wrote {summary_path}")

    md_path = output_dir / "candidate_ceiling_summary.md"
    md_path.write_text(format_summary_markdown(result), encoding="utf-8")
    print(f"Wrote {md_path}")

    # Print key findings
    s = result["summary"]
    print()
    print("=== Candidate Recall Ceiling ===")
    print(f"BM25 alone (top-100):  {s['bm25_alone_recall']:.4f}")
    print(f"Dense alone (top-100): {s['dense_alone_recall']:.4f}")
    print(f"Union ceiling:          {s['recall_ceiling_abs']:.4f}")
    print(f"Gap from BM25 → union:  +{s['recall_gap_from_ceiling_bm25']:.4f}")
    print(f"Queries missed by both:  {s['queries_missed_by_both']} / {s['total_queries']}")
    print(f"Verdict: {s['verdict']}")


if __name__ == "__main__":
    main()
