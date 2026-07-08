"""Analyze SciFact ranking deltas between FTS and hybrid/project runs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from open_deep_research.eval.retrieval_metrics import (
    compute_ranking_delta_summary,
    load_beir_jsonl,
    load_beir_qrels,
    load_rankings,
    rank_of_any_relevant,
)
from open_deep_research.retrieval.chunk_retriever import title_entity_overlap_score


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", default="data/eval/beir/scifact")
    parser.add_argument("--split", default="test")
    parser.add_argument("--fts-rankings", required=True)
    parser.add_argument("--candidate-rankings", required=True)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument(
        "--candidate-label",
        default="candidate",
        help="Human-readable label for the candidate ranking profile.",
    )
    return parser.parse_args()


def _rank_of_any_gold(ranking: list[str], gold_doc_ids: set[str]) -> int | None:
    return rank_of_any_relevant(ranking, gold_doc_ids)


def _suspected_reason(
    *,
    fts_rank: int | None,
    candidate_rank: int | None,
    helpful_promotions: list[dict[str, Any]],
    harmful_promotions: list[dict[str, Any]],
    near_tie: bool,
) -> list[str]:
    reasons: list[str] = []
    if fts_rank is not None and candidate_rank is None:
        reasons.append("candidate_dropped_gold")
    if fts_rank is not None and candidate_rank is not None and candidate_rank > fts_rank:
        reasons.append("candidate_reranked_gold_lower")
    if helpful_promotions:
        reasons.append("title_entity_helpful")
    if harmful_promotions:
        reasons.append("title_entity_promoted_non_gold")
    if near_tie:
        reasons.append("bm25_near_tie_proxy")
    if not reasons:
        reasons.append("ranking_equal_or_no_clear_signal")
    return reasons


def _doc_lookup(corpus: dict[str, dict[str, Any]], doc_id: str) -> dict[str, Any]:
    row = corpus.get(str(doc_id), {})
    return {
        "doc_id": str(doc_id),
        "title": str(row.get("title") or ""),
        "text": str(row.get("text") or ""),
    }


def _rank_lookup(ranking: list[str]) -> dict[str, int]:
    return {str(doc_id): index for index, doc_id in enumerate(ranking, start=1)}


def _top_docs(
    *,
    ranking: list[str],
    gold_doc_ids: set[str],
    corpus: dict[str, dict[str, Any]],
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for rank, doc_id in enumerate(ranking[:limit], start=1):
        doc = _doc_lookup(corpus, doc_id)
        items.append(
            {
                "rank": rank,
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "is_gold": doc["doc_id"] in gold_doc_ids,
                "title_entity_score": round(
                    title_entity_overlap_score(query, doc["title"]),
                    4,
                ),
            }
        )
    return items


def _gold_titles(
    *,
    gold_doc_ids: set[str],
    corpus: dict[str, dict[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for doc_id in sorted(gold_doc_ids):
        doc = _doc_lookup(corpus, doc_id)
        items.append(
            {
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "title_entity_score": round(
                    title_entity_overlap_score(query, doc["title"]),
                    4,
                ),
            }
        )
    return items


def _promoted_non_gold_docs(
    *,
    baseline_ranking: list[str],
    candidate_ranking: list[str],
    gold_doc_ids: set[str],
    corpus: dict[str, dict[str, Any]],
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    baseline_by_doc = _rank_lookup(baseline_ranking)
    candidate_by_doc = _rank_lookup(candidate_ranking)
    promoted: list[dict[str, Any]] = []
    for doc_id in candidate_ranking[:limit]:
        if doc_id in gold_doc_ids:
            continue
        candidate_rank = candidate_by_doc.get(doc_id)
        baseline_rank = baseline_by_doc.get(doc_id)
        if candidate_rank is None:
            continue
        if baseline_rank is not None and candidate_rank >= baseline_rank:
            continue
        doc = _doc_lookup(corpus, doc_id)
        promoted.append(
            {
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "candidate_rank": candidate_rank,
                "baseline_rank": baseline_rank,
                "title_entity_score": round(
                    title_entity_overlap_score(query, doc["title"]),
                    4,
                ),
            }
        )
    return promoted


def _helpful_gold_promotions(
    *,
    baseline_ranking: list[str],
    candidate_ranking: list[str],
    gold_doc_ids: set[str],
    corpus: dict[str, dict[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    baseline_by_doc = _rank_lookup(baseline_ranking)
    candidate_by_doc = _rank_lookup(candidate_ranking)
    promoted: list[dict[str, Any]] = []
    for doc_id in sorted(gold_doc_ids):
        baseline_rank = baseline_by_doc.get(doc_id)
        candidate_rank = candidate_by_doc.get(doc_id)
        if baseline_rank is None or candidate_rank is None or candidate_rank >= baseline_rank:
            continue
        doc = _doc_lookup(corpus, doc_id)
        promoted.append(
            {
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "candidate_rank": candidate_rank,
                "baseline_rank": baseline_rank,
                "title_entity_score": round(
                    title_entity_overlap_score(query, doc["title"]),
                    4,
                ),
            }
        )
    return promoted


def _near_tie_proxy(
    *,
    baseline_ranking: list[str],
    gold_doc_ids: set[str],
    promoted_non_gold_docs: list[dict[str, Any]],
) -> bool:
    if not promoted_non_gold_docs:
        return False
    gold_ranks = [
        rank
        for doc_id, rank in _rank_lookup(baseline_ranking).items()
        if doc_id in gold_doc_ids
    ]
    if not gold_ranks:
        return False
    best_gold_rank = min(gold_ranks)
    best_promoted_rank = min(
        int(item["candidate_rank"])
        for item in promoted_non_gold_docs
        if item.get("candidate_rank") is not None
    )
    return abs(best_gold_rank - best_promoted_rank) <= 2


def main() -> None:
    args = parse_args()
    dataset_dir = Path(args.dataset_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    qrels = load_beir_qrels(dataset_dir / "qrels" / f"{args.split}.tsv")
    queries = load_beir_jsonl(dataset_dir / "queries.jsonl")
    corpus = load_beir_jsonl(dataset_dir / "corpus.jsonl")
    fts_rankings = load_rankings(args.fts_rankings)
    candidate_rankings = load_rankings(args.candidate_rankings)

    baseline_hit_candidate_miss: list[dict[str, Any]] = []
    candidate_hit_baseline_miss: list[dict[str, Any]] = []
    both_hit_rank_delta: list[dict[str, Any]] = []
    helpful_cases: list[dict[str, Any]] = []
    harmful_cases: list[dict[str, Any]] = []
    near_tie_cases: list[dict[str, Any]] = []
    for query_id, gold_docs in qrels.items():
        gold_doc_ids = set(gold_docs)
        fts_ranking = fts_rankings.get(query_id, [])
        candidate_ranking = candidate_rankings.get(query_id, [])
        fts_rank = _rank_of_any_gold(fts_ranking[: args.k], gold_doc_ids)
        candidate_rank = _rank_of_any_gold(candidate_ranking[: args.k], gold_doc_ids)
        query = str((queries.get(query_id) or {}).get("text", ""))
        promoted_non_gold_docs = _promoted_non_gold_docs(
            baseline_ranking=fts_ranking,
            candidate_ranking=candidate_ranking,
            gold_doc_ids=gold_doc_ids,
            corpus=corpus,
            query=query,
            limit=args.k,
        )
        helpful_gold_promotions = _helpful_gold_promotions(
            baseline_ranking=fts_ranking,
            candidate_ranking=candidate_ranking,
            gold_doc_ids=gold_doc_ids,
            corpus=corpus,
            query=query,
        )
        near_tie = _near_tie_proxy(
            baseline_ranking=fts_ranking,
            gold_doc_ids=gold_doc_ids,
            promoted_non_gold_docs=promoted_non_gold_docs,
        )
        case = {
            "query_id": query_id,
            "query": query,
            "gold_doc_ids": sorted(gold_doc_ids),
            "gold_titles": _gold_titles(
                gold_doc_ids=gold_doc_ids,
                corpus=corpus,
                query=query,
            ),
            "fts_gold_rank": fts_rank,
            "candidate_gold_rank": candidate_rank,
            "rank_delta": (
                candidate_rank - fts_rank
                if fts_rank is not None and candidate_rank is not None
                else None
            ),
            "near_tie_proxy": near_tie,
            "fts_top_k": _top_docs(
                ranking=fts_ranking,
                gold_doc_ids=gold_doc_ids,
                corpus=corpus,
                query=query,
                limit=args.k,
            ),
            "candidate_top_k": _top_docs(
                ranking=candidate_ranking,
                gold_doc_ids=gold_doc_ids,
                corpus=corpus,
                query=query,
                limit=args.k,
            ),
            "promoted_non_gold_docs": promoted_non_gold_docs,
            "helpful_gold_promotions": helpful_gold_promotions,
            "suspected_reason": _suspected_reason(
                fts_rank=fts_rank,
                candidate_rank=candidate_rank,
                helpful_promotions=helpful_gold_promotions,
                harmful_promotions=promoted_non_gold_docs,
                near_tie=near_tie,
            ),
        }
        if fts_rank is not None and candidate_rank is None:
            baseline_hit_candidate_miss.append(case)
            harmful_cases.append(case)
        elif candidate_rank is not None and fts_rank is None:
            candidate_hit_baseline_miss.append(case)
            helpful_cases.append(case)
        elif fts_rank is not None and candidate_rank is not None:
            both_hit_rank_delta.append(case)
            if candidate_rank < fts_rank:
                helpful_cases.append(case)
            elif candidate_rank > fts_rank:
                harmful_cases.append(case)
        if near_tie:
            near_tie_cases.append(case)

    both_hit_rank_delta.sort(
        key=lambda item: item["rank_delta"] if item["rank_delta"] is not None else 0,
        reverse=True,
    )
    summary = compute_ranking_delta_summary(
        qrels=qrels,
        baseline_rankings=fts_rankings,
        candidate_rankings=candidate_rankings,
        k=args.k,
    )
    helpful_cases.sort(key=lambda item: item.get("rank_delta") or 0)
    harmful_cases.sort(key=lambda item: item.get("rank_delta") or 0, reverse=True)
    near_tie_cases.sort(
        key=lambda item: (
            0 if item.get("near_tie_proxy") else 1,
            -(len(item.get("promoted_non_gold_docs") or [])),
        )
    )
    analysis_summary = {
        "candidate_label": args.candidate_label,
        "comparison_k": args.k,
        "rank_delta_summary": summary,
        "helpful_case_count": len(helpful_cases),
        "harmful_case_count": len(harmful_cases),
        "near_tie_case_count": len(near_tie_cases),
        "candidate_dropped_gold_count": len(baseline_hit_candidate_miss),
        "candidate_rescued_gold_count": len(candidate_hit_baseline_miss),
        "harmful_queries": [item["query_id"] for item in harmful_cases],
        "helpful_queries": [item["query_id"] for item in helpful_cases],
        "near_tie_queries": [item["query_id"] for item in near_tie_cases],
    }
    (output_dir / "baseline_hit_candidate_miss.json").write_text(
        json.dumps(baseline_hit_candidate_miss, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "candidate_hit_baseline_miss.json").write_text(
        json.dumps(candidate_hit_baseline_miss, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "both_hit_rank_delta.json").write_text(
        json.dumps(both_hit_rank_delta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "helpful_cases.json").write_text(
        json.dumps(helpful_cases, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "harmful_cases.json").write_text(
        json.dumps(harmful_cases, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "near_tie_cases.json").write_text(
        json.dumps(near_tie_cases, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "rank_delta_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    (output_dir / "analysis_summary.json").write_text(
        json.dumps(analysis_summary, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    report_lines = [
        f"# {args.candidate_label} Failure Analysis",
        "",
        f"- comparison_k: {args.k}",
        f"- harmful_case_count: {len(harmful_cases)}",
        f"- helpful_case_count: {len(helpful_cases)}",
        f"- near_tie_case_count: {len(near_tie_cases)}",
        f"- candidate_dropped_gold_count: {len(baseline_hit_candidate_miss)}",
        f"- candidate_rescued_gold_count: {len(candidate_hit_baseline_miss)}",
        "",
        "## Harmful Cases",
        "",
    ]
    for item in harmful_cases[:20]:
        promoted_titles = "; ".join(
            f"{doc['doc_id']}:{doc['title']} (r={doc['candidate_rank']}, te={doc['title_entity_score']})"
            for doc in item.get("promoted_non_gold_docs", [])
        ) or "(none)"
        report_lines.extend(
            [
                f"## {item['query_id']}",
                "",
                f"- Query: {item['query']}",
                f"- Gold: {', '.join(item['gold_doc_ids'])}",
                f"- FTS rank: {item['fts_gold_rank']}",
                f"- Candidate rank: {item['candidate_gold_rank']}",
                f"- Near-tie proxy: {item['near_tie_proxy']}",
                f"- Promoted non-gold titles: {promoted_titles}",
                f"- Suspected reason: {', '.join(item['suspected_reason'])}",
                "",
            ]
        )
    report_lines.extend(["## Helpful Cases", ""])
    for item in helpful_cases[:20]:
        helpful_titles = "; ".join(
            f"{doc['doc_id']}:{doc['title']} (from {doc['baseline_rank']} to {doc['candidate_rank']}, te={doc['title_entity_score']})"
            for doc in item.get("helpful_gold_promotions", [])
        ) or "(none)"
        report_lines.extend(
            [
                f"## {item['query_id']}",
                "",
                f"- Query: {item['query']}",
                f"- FTS rank: {item['fts_gold_rank']}",
                f"- Candidate rank: {item['candidate_gold_rank']}",
                f"- Helpful gold titles: {helpful_titles}",
                "",
            ]
        )
    report_lines.extend(["## Near-Tie Cases", ""])
    for item in near_tie_cases[:20]:
        report_lines.extend(
            [
                f"- {item['query_id']}: FTS rank {item['fts_gold_rank']} -> candidate rank {item['candidate_gold_rank']}",
            ]
        )
    (output_dir / "failure_analysis.md").write_text(
        "\n".join(report_lines),
        encoding="utf-8",
    )
    print(json.dumps(analysis_summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
