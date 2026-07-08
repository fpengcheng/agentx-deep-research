"""Evaluate retrieval against the local BEIR SciFact split."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from open_deep_research.configuration import Configuration
from open_deep_research.eval.retrieval_metrics import (
    Rankings,
    compute_retrieval_metrics,
    load_beir_jsonl,
    load_beir_qrels,
    load_rankings,
    write_retrieval_metrics,
)
from open_deep_research.evidence import (
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
)
from open_deep_research.retrieval.chunk_retriever import HybridChunkRetriever


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        default="data/eval/beir/scifact",
        help="Path containing BEIR SciFact corpus.jsonl, queries.jsonl, and qrels/.",
    )
    parser.add_argument(
        "--split",
        default="test",
        help="Qrels split name under qrels/, for example test or train.",
    )
    parser.add_argument(
        "--run-file",
        help="Optional ranked run file. Supports JSON, JSONL, TSV, or TREC run format.",
    )
    parser.add_argument(
        "--db",
        help="Optional EvidenceStore DB path for local SciFact retrieval. Defaults to a temp DB.",
    )
    parser.add_argument(
        "--rebuild-db",
        action="store_true",
        help="Re-ingest SciFact corpus even if the DB appears to contain documents.",
    )
    parser.add_argument(
        "--enable-hybrid",
        action="store_true",
        help="Enable project hybrid scoring instead of FTS/BM25-only chunk ranking.",
    )
    parser.add_argument(
        "--ranking-profile",
        help="Optional retrieval_ranking_profile override, e.g. fts_only or hybrid_static_academic.",
    )
    parser.add_argument(
        "--ks",
        default="5,10,20",
        help="Comma-separated cutoffs. Default: 5,10,20.",
    )
    parser.add_argument(
        "--ranking-limit",
        type=int,
        default=20,
        help="Number of documents to retrieve per query when no --run-file is provided.",
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        help="Optional cap for smoke tests. Evaluates the first N qrels queries.",
    )
    parser.add_argument(
        "--output",
        help="Optional metrics JSON output path.",
    )
    parser.add_argument(
        "--rankings-output",
        help="Optional JSON output path for generated local retrieval rankings.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv(".env")
    args = parse_args()
    dataset_dir = Path(args.dataset_dir)
    k_values = _parse_k_values(args.ks)
    qrels_path = dataset_dir / "qrels" / f"{args.split}.tsv"
    qrels = load_beir_qrels(qrels_path)
    qrels = _limit_qrels(qrels, args.max_queries)

    if args.run_file:
        rankings = load_rankings(args.run_file)
        retrieval_mode = "run_file"
    else:
        with _db_path_context(args.db) as db_path:
            rankings = run_local_scifact_retrieval(
                dataset_dir=dataset_dir,
                qrels=qrels,
                db_path=db_path,
                limit=args.ranking_limit,
                enable_hybrid=args.enable_hybrid,
                ranking_profile=args.ranking_profile,
                rebuild_db=args.rebuild_db,
            )
        retrieval_mode = args.ranking_profile or (
            "project_hybrid" if args.enable_hybrid else "project_fts"
        )

    metrics = compute_retrieval_metrics(
        qrels=qrels,
        rankings=rankings,
        k_values=k_values,
    )
    extra_payload = {
        "dataset": "beir/scifact",
        "dataset_dir": str(dataset_dir),
        "split": args.split,
        "retrieval_mode": retrieval_mode,
        "ranking_limit": args.ranking_limit,
    }

    payload = metrics.to_dict()
    payload.update(extra_payload)
    if args.output:
        write_retrieval_metrics(
            metrics=metrics,
            output_path=args.output,
            extra_payload=extra_payload,
        )
    if args.rankings_output:
        rankings_path = Path(args.rankings_output)
        rankings_path.parent.mkdir(parents=True, exist_ok=True)
        rankings_path.write_text(
            json.dumps({"rankings": rankings}, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def run_local_scifact_retrieval(
    *,
    dataset_dir: Path,
    qrels: dict[str, dict[str, float]],
    db_path: Path,
    limit: int,
    enable_hybrid: bool,
    ranking_profile: str | None = None,
    rebuild_db: bool,
) -> Rankings:
    """Ingest local SciFact as one chunk per document and run project chunk retrieval."""

    corpus = load_beir_jsonl(dataset_dir / "corpus.jsonl")
    queries = load_beir_jsonl(dataset_dir / "queries.jsonl")
    store = EvidenceStore(str(db_path))
    if rebuild_db or not _db_has_documents(db_path):
        _ingest_scifact_corpus(store=store, corpus=corpus)

    configurable = Configuration.from_runnable_config(
        {
            "configurable": {
                "enable_chunk_level_evidence": True,
                "enable_fulltext_ingestion": True,
                "enable_hybrid_retrieval": enable_hybrid,
                "retrieval_ranking_profile": (
                    ranking_profile
                    or ("hybrid_current" if enable_hybrid else "fts_only")
                ),
                "evidence_store_path": str(db_path),
            }
        }
    )
    retriever = HybridChunkRetriever(store=store, configurable=configurable)
    run_id = f"beir-scifact-{uuid.uuid4().hex[:12]}"
    rankings: Rankings = {}
    for query_id in qrels:
        query = queries.get(query_id)
        if query is None:
            rankings[query_id] = []
            continue
        matches = retriever.retrieve(
            query=str(query.get("text") or ""),
            run_id=run_id,
            task_id=f"beir-scifact:{query_id}",
            limit=limit,
            write_scores=False,
        )
        rankings[query_id] = [match.document.document_id for match in matches]
    return rankings


def _ingest_scifact_corpus(
    *,
    store: EvidenceStore,
    corpus: dict[str, dict[str, Any]],
) -> None:
    timestamp = datetime.now(UTC).isoformat()
    chunks: list[EvidenceChunkRecord] = []
    for doc_id, row in corpus.items():
        title = str(row.get("title") or "")
        text = str(row.get("text") or "")
        combined_text = f"{title}\n\n{text}".strip()
        content_hash = hashlib.sha256(combined_text.encode("utf-8")).hexdigest()
        store.write_document(
            DocumentRecord(
                document_id=doc_id,
                canonical_url=f"beir:scifact:{doc_id}",
                original_url=f"beir:scifact:{doc_id}",
                title=title,
                domain="beir-scifact",
                source_family="peer_reviewed_journal",
                fetched_at=timestamp,
                content_type="text/plain",
                content_hash=content_hash,
                parser_version="beir_scifact_v1",
                credibility_score=1.0,
                source_constraint_score=1.0,
                metadata={"beir_dataset": "scifact"},
            )
        )
        chunks.append(
            EvidenceChunkRecord(
                chunk_id=f"SCIFACT_{doc_id}",
                document_id=doc_id,
                text=combined_text,
                section_title=title or None,
                char_start=0,
                char_end=len(combined_text),
                token_count=max(1, len(combined_text.split())),
                chunk_hash=content_hash,
                created_at=timestamp,
                metadata={"beir_corpus_id": doc_id},
            )
        )
    store.write_chunks(chunks)


def _db_has_documents(db_path: Path) -> bool:
    if not db_path.exists():
        return False
    try:
        with sqlite3.connect(db_path) as connection:
            row = connection.execute("SELECT COUNT(*) FROM documents").fetchone()
    except sqlite3.Error:
        return False
    return bool(row and int(row[0]) > 0)


def _limit_qrels(
    qrels: dict[str, dict[str, float]],
    max_queries: int | None,
) -> dict[str, dict[str, float]]:
    if max_queries is None:
        return qrels
    if max_queries <= 0:
        raise ValueError("--max-queries must be positive when provided.")
    return dict(list(qrels.items())[:max_queries])


def _parse_k_values(raw_value: str) -> list[int]:
    values: list[int] = []
    for part in raw_value.split(","):
        value = part.strip()
        if not value:
            continue
        values.append(int(value))
    if not values:
        raise ValueError("--ks must include at least one positive integer.")
    return values


class _db_path_context:
    def __init__(self, db_path: str | None) -> None:
        self.db_path = Path(db_path) if db_path else None
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None

    def __enter__(self) -> Path:
        if self.db_path is not None:
            return self.db_path
        self._temp_dir = tempfile.TemporaryDirectory()
        return Path(self._temp_dir.name) / "scifact_evidence.db"

    def __exit__(self, *exc_info: object) -> None:
        if self._temp_dir is not None:
            self._temp_dir.cleanup()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"eval_beir_scifact_retrieval failed: {exc}", file=sys.stderr)
        raise
