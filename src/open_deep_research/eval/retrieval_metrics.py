"""BEIR/IR-style retrieval metrics for ranked document results."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

Qrels = dict[str, dict[str, float]]
Rankings = dict[str, list[str]]


@dataclass
class RetrievalMetrics:
    """Aggregate retrieval metrics for a ranked run against qrels."""

    num_queries: int
    num_ranked_queries: int
    num_relevant_judgements: int
    k_values: list[int]
    precision_at_k: dict[str, float]
    recall_at_k: dict[str, float]
    ndcg_at_k: dict[str, float]
    map_at_k: dict[str, float]
    mrr_at_k: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["metrics"] = flatten_retrieval_metrics(self)
        return payload


def compute_retrieval_metrics(
    *,
    qrels: Qrels,
    rankings: Rankings,
    k_values: list[int] | tuple[int, ...] = (5, 10, 20),
) -> RetrievalMetrics:
    """Compute Precision/Recall/NDCG/MAP/MRR at each requested cutoff."""

    normalized_ks = sorted({int(k) for k in k_values if int(k) > 0})
    if not normalized_ks:
        raise ValueError("At least one positive k value is required.")

    eval_qrels = {
        str(query_id): {
            str(doc_id): float(score)
            for doc_id, score in doc_scores.items()
            if float(score) > 0
        }
        for query_id, doc_scores in qrels.items()
    }
    eval_qrels = {
        query_id: doc_scores
        for query_id, doc_scores in eval_qrels.items()
        if doc_scores
    }
    if not eval_qrels:
        raise ValueError("Qrels must contain at least one positive relevance judgement.")

    deduped_rankings = {
        str(query_id): _dedupe_doc_ids(doc_ids)
        for query_id, doc_ids in rankings.items()
    }
    precision: dict[str, float] = {}
    recall: dict[str, float] = {}
    ndcg: dict[str, float] = {}
    map_scores: dict[str, float] = {}
    mrr: dict[str, float] = {}

    for k in normalized_ks:
        precision_values: list[float] = []
        recall_values: list[float] = []
        ndcg_values: list[float] = []
        ap_values: list[float] = []
        rr_values: list[float] = []

        for query_id, relevant_docs in eval_qrels.items():
            ranking = deduped_rankings.get(query_id, [])
            top_k = ranking[:k]
            precision_values.append(_precision_at_k(top_k, relevant_docs, k))
            recall_values.append(_recall_at_k(top_k, relevant_docs))
            ndcg_values.append(_ndcg_at_k(top_k, relevant_docs, k))
            ap_values.append(_average_precision_at_k(top_k, relevant_docs, k))
            rr_values.append(_reciprocal_rank_at_k(top_k, relevant_docs))

        precision[str(k)] = _mean(precision_values)
        recall[str(k)] = _mean(recall_values)
        ndcg[str(k)] = _mean(ndcg_values)
        map_scores[str(k)] = _mean(ap_values)
        mrr[str(k)] = _mean(rr_values)

    return RetrievalMetrics(
        num_queries=len(eval_qrels),
        num_ranked_queries=sum(1 for query_id in eval_qrels if deduped_rankings.get(query_id)),
        num_relevant_judgements=sum(len(doc_scores) for doc_scores in eval_qrels.values()),
        k_values=normalized_ks,
        precision_at_k=precision,
        recall_at_k=recall,
        ndcg_at_k=ndcg,
        map_at_k=map_scores,
        mrr_at_k=mrr,
    )


def flatten_retrieval_metrics(metrics: RetrievalMetrics) -> dict[str, float]:
    """Return BEIR-style flat metric names such as recall_at_10."""

    flat: dict[str, float] = {}
    families = {
        "precision": metrics.precision_at_k,
        "recall": metrics.recall_at_k,
        "ndcg": metrics.ndcg_at_k,
        "map": metrics.map_at_k,
        "mrr": metrics.mrr_at_k,
    }
    for family, values_by_k in families.items():
        for k, value in values_by_k.items():
            flat[f"{family}_at_{k}"] = value
    return flat


def compute_ranking_delta_summary(
    *,
    qrels: Qrels,
    baseline_rankings: Rankings,
    candidate_rankings: Rankings,
    k: int = 10,
) -> dict[str, Any]:
    """Compare candidate rankings against a baseline at cutoff ``k``."""

    if k <= 0:
        raise ValueError("k must be positive.")
    eval_qrels = {
        str(query_id): {
            str(doc_id)
            for doc_id, score in doc_scores.items()
            if float(score) > 0
        }
        for query_id, doc_scores in qrels.items()
    }
    eval_qrels = {
        query_id: doc_ids for query_id, doc_ids in eval_qrels.items() if doc_ids
    }
    fts_hit_hybrid_miss = 0
    hybrid_hit_fts_miss = 0
    both_hit_deltas: list[int] = []
    candidate_better_rank_count = 0
    candidate_worse_rank_count = 0
    candidate_equal_rank_count = 0
    for query_id, gold_doc_ids in eval_qrels.items():
        baseline_rank = rank_of_any_relevant(
            (baseline_rankings.get(query_id) or [])[:k],
            gold_doc_ids,
        )
        candidate_rank = rank_of_any_relevant(
            (candidate_rankings.get(query_id) or [])[:k],
            gold_doc_ids,
        )
        if baseline_rank is not None and candidate_rank is None:
            fts_hit_hybrid_miss += 1
        elif candidate_rank is not None and baseline_rank is None:
            hybrid_hit_fts_miss += 1
        elif baseline_rank is not None and candidate_rank is not None:
            rank_delta = candidate_rank - baseline_rank
            both_hit_deltas.append(rank_delta)
            if rank_delta < 0:
                candidate_better_rank_count += 1
            elif rank_delta > 0:
                candidate_worse_rank_count += 1
            else:
                candidate_equal_rank_count += 1

    return {
        "k": k,
        "query_count": len(eval_qrels),
        "fts_hit_hybrid_miss_count": fts_hit_hybrid_miss,
        "hybrid_hit_fts_miss_count": hybrid_hit_fts_miss,
        "both_hit_count": len(both_hit_deltas),
        "candidate_better_rank_count": candidate_better_rank_count,
        "candidate_worse_rank_count": candidate_worse_rank_count,
        "candidate_equal_rank_count": candidate_equal_rank_count,
        "avg_rank_delta_when_both_hit": (
            sum(both_hit_deltas) / len(both_hit_deltas)
            if both_hit_deltas
            else 0.0
        ),
    }


def compute_candidate_contribution(
    *,
    qrels: Qrels,
    bm25_rankings: Rankings,
    dense_rankings: Rankings,
    hybrid_rankings_by_profile: dict[str, Rankings] | None = None,
    k_values: list[int] | tuple[int, ...] = (10, 20),
    max_examples: int = 20,
) -> dict[str, Any]:
    """Compute BM25-vs-dense gold contribution diagnostics at each cutoff."""

    normalized_ks = sorted({int(k) for k in k_values if int(k) > 0})
    if not normalized_ks:
        raise ValueError("At least one positive k value is required.")
    eval_qrels = {
        str(query_id): {
            str(doc_id)
            for doc_id, score in doc_scores.items()
            if float(score) > 0
        }
        for query_id, doc_scores in qrels.items()
    }
    eval_qrels = {
        query_id: doc_ids for query_id, doc_ids in eval_qrels.items() if doc_ids
    }
    hybrid_rankings_by_profile = hybrid_rankings_by_profile or {}
    by_k: dict[str, Any] = {}
    for k in normalized_ks:
        stats: dict[str, Any] = {
            "query_count": len(eval_qrels),
            "relevant_doc_count": sum(len(doc_ids) for doc_ids in eval_qrels.values()),
            "bm25_gold_hit_queries": 0,
            "dense_gold_hit_queries": 0,
            "both_gold_hit_queries": 0,
            "bm25_unique_gold_queries": 0,
            "dense_unique_gold_queries": 0,
            "bm25_unique_gold_doc_count": 0,
            "dense_unique_gold_doc_count": 0,
            "both_gold_doc_count": 0,
            "union_gold_hit_queries": 0,
            "dense_unique_recall_gain": 0.0,
            "examples": [],
            "hybrid_profiles": {},
        }
        hybrid_stats = {
            profile: {
                "hybrid_gold_hit_queries": 0,
                "hybrid_unique_gold_queries": 0,
                "hybrid_unique_gold_doc_count": 0,
                "hybrid_lost_union_gold_queries": 0,
            }
            for profile in hybrid_rankings_by_profile
        }
        for query_id, gold_doc_ids in eval_qrels.items():
            bm25_hits = _gold_hits(bm25_rankings.get(query_id, [])[:k], gold_doc_ids)
            dense_hits = _gold_hits(dense_rankings.get(query_id, [])[:k], gold_doc_ids)
            union_hits = bm25_hits | dense_hits
            bm25_unique = bm25_hits - dense_hits
            dense_unique = dense_hits - bm25_hits
            if bm25_hits:
                stats["bm25_gold_hit_queries"] += 1
            if dense_hits:
                stats["dense_gold_hit_queries"] += 1
            if bm25_hits and dense_hits:
                stats["both_gold_hit_queries"] += 1
            if bm25_unique:
                stats["bm25_unique_gold_queries"] += 1
            if dense_unique:
                stats["dense_unique_gold_queries"] += 1
            if union_hits:
                stats["union_gold_hit_queries"] += 1
            stats["bm25_unique_gold_doc_count"] += len(bm25_unique)
            stats["dense_unique_gold_doc_count"] += len(dense_unique)
            stats["both_gold_doc_count"] += len(bm25_hits & dense_hits)
            if (bm25_unique or dense_unique) and len(stats["examples"]) < max_examples:
                stats["examples"].append(
                    {
                        "query_id": query_id,
                        "gold_docs": sorted(gold_doc_ids),
                        "bm25_gold_hits": sorted(bm25_hits),
                        "dense_gold_hits": sorted(dense_hits),
                        "bm25_unique_gold": sorted(bm25_unique),
                        "dense_unique_gold": sorted(dense_unique),
                    }
                )
            for profile, rankings in hybrid_rankings_by_profile.items():
                hybrid_hits = _gold_hits(rankings.get(query_id, [])[:k], gold_doc_ids)
                hybrid_unique = hybrid_hits - union_hits
                if hybrid_hits:
                    hybrid_stats[profile]["hybrid_gold_hit_queries"] += 1
                if hybrid_unique:
                    hybrid_stats[profile]["hybrid_unique_gold_queries"] += 1
                    hybrid_stats[profile]["hybrid_unique_gold_doc_count"] += len(hybrid_unique)
                if union_hits and not hybrid_hits:
                    hybrid_stats[profile]["hybrid_lost_union_gold_queries"] += 1
        if stats["query_count"]:
            stats["dense_unique_recall_gain"] = (
                stats["dense_unique_gold_queries"] / stats["query_count"]
            )
        stats["hybrid_profiles"] = hybrid_stats
        by_k[str(k)] = stats
    return {
        "k_values": normalized_ks,
        "by_k": by_k,
        "description": (
            "Compares qrels gold hits in BM25/FTS rankings and dense-only rankings. "
            "dense_unique_gold means dense retrieved a relevant doc within k that BM25 did not."
        ),
    }


def rank_of_any_relevant(
    ranking: list[str],
    relevant_doc_ids: set[str],
) -> int | None:
    """Return the 1-based rank of the first relevant doc, if any."""

    for index, doc_id in enumerate(ranking, start=1):
        if str(doc_id) in relevant_doc_ids:
            return index
    return None


def _gold_hits(ranking: list[str], relevant_doc_ids: set[str]) -> set[str]:
    return {
        str(doc_id)
        for doc_id in _dedupe_doc_ids(ranking)
        if str(doc_id) in relevant_doc_ids
    }


def load_beir_qrels(path: str | Path, *, min_score: float = 1.0) -> Qrels:
    """Load BEIR qrels TSV files into query -> doc -> relevance mappings."""

    qrels_path = Path(path)
    qrels: Qrels = {}
    with qrels_path.open(encoding="utf-8") as handle:
        first_line = handle.readline()
        if not first_line:
            return qrels
        rows = handle if _looks_like_qrels_header(first_line) else [first_line, *handle]
        for raw_line in rows:
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                parts = line.split()
            if len(parts) < 3:
                continue
            query_id, doc_id, score_text = parts[0], parts[1], parts[2]
            try:
                score = float(score_text)
            except ValueError:
                continue
            if score < min_score:
                continue
            qrels.setdefault(str(query_id), {})[str(doc_id)] = score
    return qrels


def load_beir_jsonl(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load BEIR corpus/queries JSONL keyed by the required ``_id`` field."""

    rows: dict[str, dict[str, Any]] = {}
    with Path(path).open(encoding="utf-8") as handle:
        for raw_line in handle:
            if not raw_line.strip():
                continue
            row = json.loads(raw_line)
            row_id = str(row["_id"])
            rows[row_id] = row
    return rows


def load_rankings(path: str | Path) -> Rankings:
    """Load ranked results from JSON, JSONL, TSV, or TREC run files."""

    rankings_path = Path(path)
    suffix = rankings_path.suffix.lower()
    if suffix == ".json":
        return _load_json_rankings(rankings_path)
    if suffix == ".jsonl":
        return _load_jsonl_rankings(rankings_path)
    return _load_text_rankings(rankings_path)


def write_retrieval_metrics(
    *,
    metrics: RetrievalMetrics,
    output_path: str | Path,
    extra_payload: dict[str, Any] | None = None,
) -> None:
    """Write retrieval metrics as JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = metrics.to_dict()
    if extra_payload:
        payload.update(extra_payload)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _precision_at_k(ranking: list[str], relevant_docs: dict[str, float], k: int) -> float:
    if k <= 0:
        return 0.0
    hits = sum(1 for doc_id in ranking[:k] if doc_id in relevant_docs)
    return hits / k


def _recall_at_k(ranking: list[str], relevant_docs: dict[str, float]) -> float:
    if not relevant_docs:
        return 0.0
    hits = sum(1 for doc_id in ranking if doc_id in relevant_docs)
    return hits / len(relevant_docs)


def _ndcg_at_k(ranking: list[str], relevant_docs: dict[str, float], k: int) -> float:
    gains = [relevant_docs.get(doc_id, 0.0) for doc_id in ranking[:k]]
    dcg = _dcg(gains)
    ideal_gains = sorted(relevant_docs.values(), reverse=True)[:k]
    idcg = _dcg(ideal_gains)
    if idcg <= 0:
        return 0.0
    return dcg / idcg


def _average_precision_at_k(
    ranking: list[str],
    relevant_docs: dict[str, float],
    k: int,
) -> float:
    if not relevant_docs:
        return 0.0
    hits = 0
    precision_sum = 0.0
    seen_relevant: set[str] = set()
    for rank, doc_id in enumerate(ranking[:k], start=1):
        if doc_id not in relevant_docs or doc_id in seen_relevant:
            continue
        seen_relevant.add(doc_id)
        hits += 1
        precision_sum += hits / rank
    denominator = min(len(relevant_docs), k)
    return precision_sum / denominator if denominator else 0.0


def _reciprocal_rank_at_k(ranking: list[str], relevant_docs: dict[str, float]) -> float:
    for rank, doc_id in enumerate(ranking, start=1):
        if doc_id in relevant_docs:
            return 1 / rank
    return 0.0


def _dcg(gains: list[float]) -> float:
    return sum(
        ((2**gain) - 1) / math.log2(index + 2)
        for index, gain in enumerate(gains)
    )


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _dedupe_doc_ids(doc_ids: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for doc_id in doc_ids:
        normalized = str(doc_id)
        if normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def _looks_like_qrels_header(line: str) -> bool:
    normalized = line.lower().replace("_", "-")
    return "query-id" in normalized and "corpus-id" in normalized


def _load_json_rankings(path: Path) -> Rankings:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and "rankings" in payload:
        payload = payload["rankings"]
    if not isinstance(payload, dict):
        raise ValueError("JSON rankings must be a query-id keyed object.")
    rankings: Rankings = {}
    for query_id, value in payload.items():
        rankings[str(query_id)] = _ranking_value_to_doc_ids(value)
    return rankings


def _load_jsonl_rankings(path: Path) -> Rankings:
    rankings: Rankings = {}
    with path.open(encoding="utf-8") as handle:
        for raw_line in handle:
            if not raw_line.strip():
                continue
            row = json.loads(raw_line)
            query_id = row.get("query_id") or row.get("qid") or row.get("_id")
            if query_id is None:
                raise ValueError("JSONL ranking rows must include query_id, qid, or _id.")
            value = row.get("doc_ids") or row.get("ranking") or row.get("results") or []
            rankings[str(query_id)] = _ranking_value_to_doc_ids(value)
    return rankings


def _load_text_rankings(path: Path) -> Rankings:
    rankings: Rankings = {}
    rows_by_query: dict[str, list[tuple[int, float, int, str]]] = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle):
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                parts = line.split()
            if line_number == 0 and _looks_like_run_header(parts):
                continue
            if len(parts) >= 6:
                query_id, doc_id = parts[0], parts[2]
                rank = _safe_int(parts[3], default=line_number + 1)
                score = _safe_float(parts[4], default=0.0)
            elif len(parts) >= 3:
                query_id, doc_id = parts[0], parts[1]
                rank = _safe_int(parts[2], default=line_number + 1)
                score = _safe_float(parts[3], default=0.0) if len(parts) >= 4 else 0.0
            else:
                continue
            rows_by_query.setdefault(str(query_id), []).append(
                (rank, -score, line_number, str(doc_id))
            )
    for query_id, rows in rows_by_query.items():
        rows.sort()
        rankings[query_id] = [doc_id for _, _, _, doc_id in rows]
    return rankings


def _ranking_value_to_doc_ids(value: Any) -> list[str]:
    if isinstance(value, dict):
        value = value.get("doc_ids") or value.get("ranking") or value.get("results") or []
    if not isinstance(value, list):
        raise ValueError("Ranking values must be lists of doc ids or result objects.")
    doc_ids: list[str] = []
    for item in value:
        if isinstance(item, str | int):
            doc_ids.append(str(item))
        elif isinstance(item, dict):
            doc_id = item.get("doc_id") or item.get("corpus_id") or item.get("_id") or item.get("id")
            if doc_id is not None:
                doc_ids.append(str(doc_id))
    return doc_ids


def _looks_like_run_header(parts: list[str]) -> bool:
    normalized = {part.lower().replace("_", "-") for part in parts}
    return bool({"query-id", "corpus-id"} & normalized) or bool({"qid", "docid"} <= normalized)


def _safe_int(value: str, *, default: int) -> int:
    try:
        return int(value)
    except ValueError:
        return default


def _safe_float(value: str, *, default: float) -> float:
    try:
        return float(value)
    except ValueError:
        return default
