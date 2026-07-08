"""Rerank SciFact top-k candidates with a short-output LLM reranker."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import AsyncOpenAI

Qrels = dict[str, dict[str, float]]
Rankings = dict[str, list[str]]


@dataclass
class RetrievalMetrics:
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", default="data/eval/beir/scifact")
    parser.add_argument(
        "--db",
        default="data/eval/beir/scifact/scifact_evidence.db",
        help="EvidenceStore DB path used to fetch document text.",
    )
    parser.add_argument(
        "--base-rankings",
        default="data/eval/beir/scifact/ablation_dense_fusion_full/hybrid_rrf_dense_80_rankings.json",
        help="Base rankings JSON produced by the hybrid_rrf_dense_80 run.",
    )
    parser.add_argument(
        "--model",
        default="qwen-flash",
        help="LLM reranker model name.",
    )
    parser.add_argument("--max-queries", type=int, default=150)
    parser.add_argument("--top-n", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--split", default="test")
    parser.add_argument("--ks", default="10,20,50,100")
    parser.add_argument(
        "--excerpt-chars",
        type=int,
        default=260,
        help="Characters kept for each candidate snippet.",
    )
    parser.add_argument(
        "--model-max-tokens",
        type=int,
        default=256,
        help="Maximum output tokens for the LLM reranker.",
    )
    parser.add_argument(
        "--api-base-url",
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        help="OpenAI-compatible API base URL for the LLM reranker.",
    )
    parser.add_argument(
        "--api-key-env",
        default="DASHSCOPE_API_KEY",
        help="Environment variable name that stores the API key.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/eval/beir/scifact/rerank_llm_top20_q150",
    )
    return parser.parse_args()


def _load_queries(path: Path) -> dict[str, str]:
    queries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        queries[str(row["_id"])] = str(row["text"])
    return queries


def _load_rankings(path: Path) -> dict[str, list[str]]:
    return json.loads(path.read_text(encoding="utf-8"))["rankings"]


def _load_doc_payloads(db_path: str, *, excerpt_chars: int) -> dict[str, dict[str, str]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT d.document_id, d.title, c.text
        FROM documents d
        JOIN evidence_chunks c ON c.document_id = d.document_id
        ORDER BY c.created_at ASC, c.chunk_id ASC
        """
    ).fetchall()
    conn.close()
    payloads: dict[str, dict[str, str]] = {}
    for row in rows:
        document_id = str(row["document_id"])
        if document_id in payloads:
            continue
        title = (row["title"] or "").strip()
        text = str(row["text"] or "").strip().replace("\n", " ")
        excerpt = text[:excerpt_chars]
        payloads[document_id] = {
            "title": title,
            "excerpt": excerpt,
        }
    return payloads


def _build_prompt(
    *,
    query_id: str,
    query_text: str,
    candidate_docs: list[str],
    doc_payloads: dict[str, dict[str, str]],
) -> str:
    lines = [
        "You are reranking candidate scientific documents for retrieval relevance.",
        "Return only one line.",
        "",
        f"Query ID: {query_id}",
        f"Query: {query_text}",
        "",
        "Task:",
        "- Rank the candidate document ids from most relevant to least relevant.",
        "- Focus on scientific claim relevance, not writing quality.",
        "- Use only the provided candidates.",
        "- Return every candidate id exactly once.",
        "- Return only a comma-separated list of doc ids.",
        "",
        "Candidates:",
    ]
    for index, doc_id in enumerate(candidate_docs, start=1):
        payload = doc_payloads.get(doc_id, {"title": "", "excerpt": ""})
        lines.extend(
            [
                f"{index}. doc_id={doc_id}",
                f"Title: {payload.get('title', '')}",
                f"Excerpt: {payload.get('excerpt', '')}",
                "",
            ]
        )
    lines.extend(
        [
            "Output format example: docA,docB,docC,...",
        ]
    )
    return "\n".join(lines)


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


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _precision_at_k(top_k: list[str], relevant_docs: dict[str, float], k: int) -> float:
    if k <= 0:
        return 0.0
    hits = sum(1 for doc_id in top_k if str(doc_id) in relevant_docs)
    return hits / k


def _recall_at_k(top_k: list[str], relevant_docs: dict[str, float]) -> float:
    if not relevant_docs:
        return 0.0
    hits = sum(1 for doc_id in top_k if str(doc_id) in relevant_docs)
    return hits / len(relevant_docs)


def _dcg_at_k(top_k: list[str], relevant_docs: dict[str, float], k: int) -> float:
    dcg = 0.0
    for index, doc_id in enumerate(top_k[:k], start=1):
        relevance = float(relevant_docs.get(str(doc_id), 0.0))
        if relevance <= 0:
            continue
        dcg += (2**relevance - 1.0) / math.log2(index + 1)
    return dcg


def _ndcg_at_k(top_k: list[str], relevant_docs: dict[str, float], k: int) -> float:
    dcg = _dcg_at_k(top_k, relevant_docs, k)
    ideal_docs = sorted(relevant_docs.values(), reverse=True)
    idcg = 0.0
    for index, relevance in enumerate(ideal_docs[:k], start=1):
        idcg += (2**float(relevance) - 1.0) / math.log2(index + 1)
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def _average_precision_at_k(top_k: list[str], relevant_docs: dict[str, float], k: int) -> float:
    if not relevant_docs:
        return 0.0
    hits = 0
    precision_sum = 0.0
    for index, doc_id in enumerate(top_k[:k], start=1):
        if str(doc_id) not in relevant_docs:
            continue
        hits += 1
        precision_sum += hits / index
    return precision_sum / len(relevant_docs)


def _reciprocal_rank_at_k(top_k: list[str], relevant_docs: dict[str, float]) -> float:
    for index, doc_id in enumerate(top_k, start=1):
        if str(doc_id) in relevant_docs:
            return 1.0 / index
    return 0.0


def flatten_retrieval_metrics(metrics: RetrievalMetrics) -> dict[str, float]:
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


def write_retrieval_metrics(
    *,
    metrics: RetrievalMetrics,
    output_path: str | Path,
    extra_payload: dict[str, Any] | None = None,
) -> None:
    payload = metrics.to_dict()
    if extra_payload:
        payload.update(extra_payload)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _looks_like_qrels_header(line: str) -> bool:
    lowered = line.strip().lower()
    return lowered.startswith("query-id") or lowered.startswith("query_id")


def load_beir_qrels(path: str | Path, *, min_score: float = 1.0) -> Qrels:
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
            if len(parts) == 3:
                query_id, doc_id, score_raw = parts
            else:
                query_id, _unused, doc_id, score_raw = parts[:4]
            score = float(score_raw)
            if score < min_score:
                continue
            qrels.setdefault(str(query_id), {})[str(doc_id)] = score
    return qrels


def compute_retrieval_metrics(
    *,
    qrels: Qrels,
    rankings: Rankings,
    k_values: list[int] | tuple[int, ...],
) -> RetrievalMetrics:
    normalized_ks = sorted({int(k) for k in k_values if int(k) > 0})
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
        precision_values = []
        recall_values = []
        ndcg_values = []
        ap_values = []
        rr_values = []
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


def _parse_k_values(raw: str) -> list[int]:
    return [int(part.strip()) for part in raw.split(",") if part.strip()]


def _normalize_order(candidate_docs: list[str], proposed: list[str]) -> list[str]:
    candidate_set = set(candidate_docs)
    normalized = [doc_id for doc_id in proposed if doc_id in candidate_set]
    seen = set(normalized)
    normalized.extend(doc_id for doc_id in candidate_docs if doc_id not in seen)
    return normalized[: len(candidate_docs)]


def _parse_doc_id_order(raw_text: str, candidate_docs: list[str]) -> list[str]:
    candidate_set = {doc_id.strip() for doc_id in candidate_docs}
    normalized_text = raw_text.replace("\n", ",")
    explicit_ids = re.findall(r"doc_id\s*=\s*([A-Za-z0-9_:-]+)", normalized_text)
    if explicit_ids:
        proposed = [doc_id for doc_id in explicit_ids if doc_id in candidate_set]
        return _normalize_order(candidate_docs, proposed)

    token_candidates = re.findall(r"[A-Za-z0-9_:-]+", normalized_text)
    proposed = [token for token in token_candidates if token in candidate_set]
    return _normalize_order(candidate_docs, proposed)


async def rerank_queries(
    *,
    model_name: str,
    queries: dict[str, str],
    base_rankings: dict[str, list[str]],
    doc_payloads: dict[str, dict[str, str]],
    max_queries: int,
    top_n: int,
    concurrency: int,
    model_max_tokens: int,
    api_base_url: str,
    api_key_env: str,
) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    load_dotenv(".env")
    api_key = os.getenv(api_key_env)
    if not api_key:
        raise RuntimeError(
            f"Missing API key environment variable: {api_key_env}"
        )
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=api_base_url,
        timeout=120,
    )

    selected_query_ids = list(base_rankings.keys())[:max_queries]
    semaphore = asyncio.Semaphore(max(1, concurrency))
    reranked: dict[str, list[str]] = {}
    trace_rows: list[dict[str, Any]] = []

    async def _rerank_one(query_id: str) -> None:
        async with semaphore:
            query_text = queries[query_id]
            base_docs = list(base_rankings[query_id])
            head_docs = base_docs[:top_n]
            tail_docs = base_docs[top_n:]
            prompt = _build_prompt(
                query_id=query_id,
                query_text=query_text,
                candidate_docs=head_docs,
                doc_payloads=doc_payloads,
            )
            started = time.perf_counter()
            response = await client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=model_max_tokens,
            )
            elapsed = time.perf_counter() - started
            content = response.choices[0].message.content or ""
            reranked_head = _parse_doc_id_order(content, head_docs)
            reranked[query_id] = reranked_head + tail_docs
            trace_rows.append(
                {
                    "query_id": query_id,
                    "base_top_docs": head_docs,
                    "reranked_top_docs": reranked_head,
                    "raw_response": content,
                    "latency_seconds": round(elapsed, 3),
                }
            )

    await asyncio.gather(*[_rerank_one(query_id) for query_id in selected_query_ids])
    for query_id in base_rankings:
        if query_id not in reranked:
            reranked[query_id] = list(base_rankings[query_id])
    trace_rows.sort(key=lambda row: selected_query_ids.index(row["query_id"]))
    return reranked, trace_rows


async def main() -> None:
    args = parse_args()
    dataset_dir = Path(args.dataset_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    queries = _load_queries(dataset_dir / "queries.jsonl")
    base_rankings = _load_rankings(Path(args.base_rankings))
    doc_payloads = _load_doc_payloads(args.db, excerpt_chars=args.excerpt_chars)

    reranked_rankings, trace_rows = await rerank_queries(
        model_name=args.model,
        queries=queries,
        base_rankings=base_rankings,
        doc_payloads=doc_payloads,
        max_queries=args.max_queries,
        top_n=args.top_n,
        concurrency=args.concurrency,
        model_max_tokens=args.model_max_tokens,
        api_base_url=args.api_base_url,
        api_key_env=args.api_key_env,
    )

    rankings_output = output_dir / "reranked_rankings.json"
    rankings_output.write_text(
        json.dumps({"rankings": reranked_rankings}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "rerank_trace.json").write_text(
        json.dumps(trace_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    qrels = load_beir_qrels(dataset_dir / "qrels" / f"{args.split}.tsv")
    limited_qrels = dict(list(qrels.items())[: args.max_queries])
    metrics = compute_retrieval_metrics(
        qrels=limited_qrels,
        rankings=reranked_rankings,
        k_values=_parse_k_values(args.ks),
    )
    extra_payload = {
        "dataset": "beir/scifact",
        "split": args.split,
        "reranker_model": args.model,
        "base_profile": "hybrid_rrf_dense_80",
        "max_queries": args.max_queries,
        "top_n": args.top_n,
        "concurrency": args.concurrency,
        "excerpt_chars": args.excerpt_chars,
        "model_max_tokens": args.model_max_tokens,
        "api_base_url": args.api_base_url,
        "api_key_env": args.api_key_env,
    }
    write_retrieval_metrics(
        metrics=metrics,
        output_path=output_dir / "reranked_metrics.json",
        extra_payload=extra_payload,
    )
    summary = {
        "metrics": metrics.to_dict()["metrics"],
        **extra_payload,
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
