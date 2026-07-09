"""Run a stable evidence-backed DAG acceptance flow and persist a summary."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver

from open_deep_research.configuration import Configuration
from open_deep_research.deep_researcher import deep_researcher_builder
from open_deep_research_app.model_routes.resolver import resolve_model_matrix
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix

DEFAULT_QUESTION = (
    "请调研 2025 年 AI 编码代理（AI coding agents）在软件工程团队中的主要落地场景、"
    "常见风险，以及适合个人项目补强的 3 个方向，并给出带来源的中文总结。"
)
DEFAULT_QUESTION_CATALOG = Path("tests/drb_mini_eval/selected_questions.jsonl")


def parse_args() -> argparse.Namespace:
    """Parse acceptance-script arguments."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="local_mock")
    parser.add_argument("--fallback", action="append", default=[])
    parser.add_argument(
        "--trace-dir",
        default="data/traces/evidence_acceptance",
    )
    parser.add_argument(
        "--results-dir",
        default="data/reports/evidence_acceptance",
    )
    parser.add_argument(
        "--evidence-db-path",
        default="data/evidence/evidence_acceptance.db",
    )
    parser.add_argument(
        "--model",
        default="deepseek:deepseek-v4-flash",
    )
    parser.add_argument(
        "--rag-profile",
        default="dag_fulltext_claim_bound_verified",
        help=(
            "RAG profile used for acceptance. Defaults to the verified full-text "
            "claim-bound profile so the run exercises chunk-level evidence."
        ),
    )
    parser.add_argument(
        "--embedding-provider",
        default="mock",
    )
    parser.add_argument(
        "--embedding-model",
        default="text-embedding-v4",
    )
    parser.add_argument(
        "--embedding-base-url",
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    parser.add_argument(
        "--question-id",
        default=None,
        help="Optional question id to load from a JSONL question catalog (for example drb_069).",
    )
    parser.add_argument(
        "--question-catalog",
        default=str(DEFAULT_QUESTION_CATALOG),
        help="JSONL catalog path used with --question-id.",
    )
    parser.add_argument(
        "--question-text",
        default=None,
        help="Direct question text override. Takes precedence over --question-id.",
    )
    return parser.parse_args()


def load_json(path: Path, default: Any = None) -> Any:
    """Load JSON if the file exists."""

    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def acceptance_depth_for_profile(rag_profile: str) -> str:
    if rag_profile == "dag_fulltext_claim_bound_verified":
        return "verified_full"
    return "deep"


def write_acceptance_config_artifacts(
    *,
    trace_dir: Path,
    args: argparse.Namespace,
    search_provider_chain: list[str],
    resolved_configuration: Configuration,
) -> None:
    model_matrix, resolved_model_matrix = resolve_model_matrix(
        WorkspaceModelMatrix(base_model=args.model)
    )
    canonical_effective_config = {
        "agentx_capability_version": "agentx_acceptance_v1",
        "depth": acceptance_depth_for_profile(args.rag_profile),
        "review_mode": "auto",
        "source_scope": "web_for_gaps",
        "rag_profile": resolved_configuration.rag_profile,
        "red_blue_enabled": resolved_configuration.red_blue_enabled,
        "red_blue_mode": resolved_configuration.red_blue_mode,
        "red_blue_enable_active_search": resolved_configuration.red_blue_enable_active_search,
        "red_blue_enable_iterative_retrieval": resolved_configuration.red_blue_enable_iterative_retrieval,
        "red_blue_active_search_write_back": resolved_configuration.red_blue_active_search_write_back,
        "allow_external_search": True,
        "search_api": str(
            getattr(
                resolved_configuration.search_api,
                "value",
                resolved_configuration.search_api,
            )
        ),
        "search_provider_chain": search_provider_chain,
        "embedding_provider": resolved_configuration.embedding_provider,
        "embedding_model": resolved_configuration.embedding_model,
        "embedding_base_url": args.embedding_base_url,
        "model_matrix": model_matrix,
        "runtime_budgets": {
            "max_dag_tasks": resolved_configuration.max_dag_tasks,
            "max_dag_concurrency": resolved_configuration.max_dag_concurrency,
            "max_task_retries": resolved_configuration.max_task_retries,
        },
    }
    write_json(trace_dir / "canonical_effective_config.json", canonical_effective_config)
    write_json(
        trace_dir / "resolved_model_matrix.json",
        {"resolved_model_matrix": resolved_model_matrix},
    )


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load a JSONL file into a list of dictionaries."""

    if not path.exists():
        raise FileNotFoundError(f"Question catalog not found: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            rows.append(json.loads(stripped))
    return rows


def resolve_question(
    *,
    question_text: str | None,
    question_id: str | None,
    question_catalog: str | None,
) -> tuple[str, dict[str, Any]]:
    """Resolve the acceptance question and its metadata."""

    if question_text:
        return question_text, {
            "id": None,
            "source": "direct_input",
            "topic": None,
            "language": None,
            "catalog_path": None,
        }

    if question_id:
        catalog_path = Path(question_catalog or DEFAULT_QUESTION_CATALOG)
        for row in load_jsonl(catalog_path):
            if str(row.get("id")) != question_id:
                continue
            query = str(row.get("query") or "").strip()
            if not query:
                raise ValueError(
                    f"Question '{question_id}' in catalog '{catalog_path}' is missing a query."
                )
            return query, {
                "id": row.get("id"),
                "source": row.get("source"),
                "topic": row.get("topic"),
                "language": row.get("language"),
                "catalog_path": str(catalog_path),
            }
        raise ValueError(
            f"Question id '{question_id}' not found in catalog '{catalog_path}'."
        )

    return DEFAULT_QUESTION, {
        "id": None,
        "source": "default_acceptance",
        "topic": None,
        "language": None,
        "catalog_path": None,
    }


def count_sqlite_rows(db_path: Path, table: str) -> int:
    """Count rows in a SQLite table, returning zero when unavailable."""

    if not db_path.exists():
        return 0
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.execute(f"SELECT COUNT(*) FROM {table}")
        return int(cursor.fetchone()[0])
    finally:
        connection.close()


def count_selected_for_writer(db_path: Path) -> int:
    """Count evidence rows that were included in writer context."""

    if not db_path.exists():
        return 0
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.execute(
            "SELECT COUNT(*) FROM evidence WHERE selected_for_writer = 1"
        )
        return int(cursor.fetchone()[0])
    finally:
        connection.close()


def fetch_quality_counts(db_path: Path) -> dict[str, int]:
    """Return evidence quality distribution from SQLite."""

    if not db_path.exists():
        return {}
    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute(
            """
            SELECT evidence_quality, COUNT(*)
            FROM evidence
            GROUP BY evidence_quality
            """
        ).fetchall()
        return {
            str(quality if quality is not None else "unknown"): int(count)
            for quality, count in rows
        }
    finally:
        connection.close()


def fetch_one_evidence_row(db_path: Path) -> dict[str, Any] | None:
    """Fetch one evidence row for structural validation."""

    if not db_path.exists():
        return None
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            "SELECT * FROM evidence ORDER BY id ASC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def count_table_rows(db_path: Path, table: str) -> int:
    """Count rows when a table exists, returning zero otherwise."""

    if not db_path.exists():
        return 0
    connection = sqlite3.connect(db_path)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        if not exists:
            return 0
        cursor = connection.execute(f"SELECT COUNT(*) FROM {table}")
        return int(cursor.fetchone()[0])
    finally:
        connection.close()


def reset_path(path: Path) -> None:
    """Remove a file or directory so the acceptance run starts cleanly."""

    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def find_latest_result_payload(results_dir: Path) -> dict[str, Any] | None:
    """Return the newest saved result artifact payload."""

    json_files = sorted(results_dir.glob("*.json"), key=lambda item: item.stat().st_mtime)
    for path in reversed(json_files):
        payload = load_json(path)
        if isinstance(payload, dict) and payload.get("save_version") == 1:
            payload["_artifact_path"] = str(path)
            return payload
    return None


async def main() -> None:
    """Run evidence-backed DAG acceptance and validate the outputs."""

    args = parse_args()
    load_dotenv(".env")
    question, question_metadata = resolve_question(
        question_text=args.question_text,
        question_id=args.question_id,
        question_catalog=args.question_catalog,
    )

    trace_dir = Path(args.trace_dir)
    results_dir = Path(args.results_dir)
    evidence_db_path = Path(args.evidence_db_path)
    fallbacks = args.fallback or ["local_mock"]
    conflicting_db_path = evidence_db_path.with_name("env_override_should_not_win.db")

    reset_path(trace_dir)
    reset_path(results_dir)
    reset_path(evidence_db_path)
    reset_path(conflicting_db_path)
    trace_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    evidence_db_path.parent.mkdir(parents=True, exist_ok=True)

    # Intentionally inject conflicting env values to prove runnable-config priority.
    os.environ["SEARCH_API"] = "duckduckgo"
    os.environ["SEARCH_PROVIDER"] = "duckduckgo"
    os.environ["SEARCH_PROVIDER_CHAIN"] = "duckduckgo"
    os.environ["SEARCH_PROVIDER_FALLBACKS"] = "duckduckgo"
    os.environ["ENABLE_DAG_RESEARCH_PLANNING"] = "false"
    os.environ["EVIDENCE_DB_PATH"] = str(conflicting_db_path)
    os.environ["EMBEDDING_PROVIDER"] = "mock"
    os.environ["EMBEDDING_MODEL"] = "env-override-should-not-win"

    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    thread_id = f"evidence-acceptance-{uuid.uuid4()}"
    search_provider_chain = [args.provider, *fallbacks]
    config = {
        "configurable": {
            "thread_id": thread_id,
            "rag_profile": args.rag_profile,
            "allow_clarification": False,
            "enable_dag_research_planning": True,
            "search_api": args.provider,
            "search_provider_chain": search_provider_chain,
            "embedding_provider": args.embedding_provider,
            "embedding_model": args.embedding_model,
            "embedding_base_url": args.embedding_base_url,
            "embedding_fallback_provider": "mock",
            "dag_trace_dir": str(trace_dir),
            "evidence_db_path": str(evidence_db_path),
            "results_output_dir": str(results_dir),
            "save_results": True,
            "research_model": args.model,
            "research_model_max_tokens": 4000,
            "compression_model": args.model,
            "compression_model_max_tokens": 4000,
            "final_report_model": args.model,
            "final_report_model_max_tokens": 5000,
            "summarization_model": args.model,
            "summarization_model_max_tokens": 2000,
            "max_structured_output_retries": 2,
            "max_dag_tasks": 5,
            "max_task_retries": 1,
            "max_dag_concurrency": 3,
            "max_concurrent_research_units": 3,
            "max_react_tool_calls": 1,
        }
    }
    resolved_configuration = Configuration.from_runnable_config(config)
    write_acceptance_config_artifacts(
        trace_dir=trace_dir,
        args=args,
        search_provider_chain=search_provider_chain,
        resolved_configuration=resolved_configuration,
    )

    final_state = await graph.ainvoke(
        {"messages": [{"role": "user", "content": question}]},
        config,
    )

    retrieval_trace = load_json(trace_dir / "retrieval_trace.json", [])
    compression_trace = load_json(trace_dir / "compression_trace.json", [])
    evidence_summary = load_json(trace_dir / "evidence_summary.json", {})
    claim_support_sets = load_json(trace_dir / "claim_support_sets.json", {})
    citation_render_trace = load_json(trace_dir / "citation_render_trace.json", {})
    writer_trace = load_json(trace_dir / "writer_trace.json", {})
    final_report_input_path = trace_dir / "final_report_input_findings.md"
    final_report_input = (
        final_report_input_path.read_text(encoding="utf-8")
        if final_report_input_path.exists()
        else ""
    )
    artifact_payload = find_latest_result_payload(results_dir)

    evidence_count = count_sqlite_rows(evidence_db_path, "evidence")
    retrieval_runs_count = count_sqlite_rows(evidence_db_path, "retrieval_runs")
    compression_runs_count = count_sqlite_rows(evidence_db_path, "compression_runs")
    document_count = count_table_rows(evidence_db_path, "documents")
    evidence_chunk_count = count_table_rows(evidence_db_path, "evidence_chunks")
    chunk_embedding_count = count_table_rows(evidence_db_path, "chunk_embeddings")
    selected_for_writer_count = count_selected_for_writer(evidence_db_path)
    quality_counts = fetch_quality_counts(evidence_db_path)
    first_evidence_row = fetch_one_evidence_row(evidence_db_path)

    dag_task_outputs = final_state.get("dag_task_outputs") or {}
    tasks_with_evidence_ids = [
        task_id
        for task_id, output in dag_task_outputs.items()
        if output.get("evidence_ids")
    ]
    tasks_missing_evidence_ids = [
        task_id
        for task_id, output in dag_task_outputs.items()
        if output.get("status") == "SUCCESS"
        and output.get("task_type") != "synthesis"
        and not output.get("evidence_ids")
    ]
    retrieval_statuses = {
        task_id: output.get("retrieval_status")
        for task_id, output in dag_task_outputs.items()
        if output.get("task_type") != "synthesis"
    }
    observed_search_providers = sorted(
        {
            output.get("search_provider")
            for output in dag_task_outputs.values()
            if output.get("search_provider")
            and output.get("search_provider") != "internal_synthesis"
        }
    )
    fallback_used_tasks = [
        row.get("task_id")
        for row in retrieval_trace
        if isinstance(row, dict) and row.get("fallback_used")
    ]
    allowed_search_providers = sorted({args.provider, *fallbacks})
    embedding_trace_rows = [
        row
        for row in compression_trace
        if isinstance(row, dict)
    ]
    observed_embedding_modes = sorted(
        {row.get("embedding_mode") for row in embedding_trace_rows if row.get("embedding_mode")}
    )
    observed_embedding_providers = sorted(
        {
            row.get("embedding_provider")
            for row in embedding_trace_rows
            if row.get("embedding_provider")
        }
    )
    observed_embedding_models = sorted(
        {row.get("embedding_model") for row in embedding_trace_rows if row.get("embedding_model")}
    )
    expected_embedding_mode = "real" if args.embedding_provider != "mock" else "mock"
    embedding_model_matches = (
        any(str(model).startswith("deterministic-mock-") for model in observed_embedding_models)
        if args.embedding_provider == "mock"
        else args.embedding_model in observed_embedding_models
    )
    writer_has_quality_field = "Quality:" in final_report_input
    writer_has_selected_stage_field = "Selected stage:" in final_report_input
    writer_has_selected_for_writer_field = "Selected for writer:" in final_report_input
    writer_has_selected_for_writer_true = "Selected for writer: true" in final_report_input
    writer_has_score_fields = all(
        marker in final_report_input
        for marker in ("Relevance score:", "MMR score:")
    )
    raw_support_sets = (
        claim_support_sets.get("support_sets")
        if isinstance(claim_support_sets, dict)
        else None
    )
    support_sets = [item for item in raw_support_sets or [] if isinstance(item, dict)]
    claim_support_summary = (
        claim_support_sets.get("summary")
        if isinstance(claim_support_sets, dict)
        else {}
    )
    support_sets_with_primary = [
        item
        for item in support_sets
        if item.get("primary_evidence") or item.get("primary_chunk_ids")
    ]
    support_sets_with_supporting = [
        item
        for item in support_sets
        if item.get("supporting_evidence") or item.get("supporting_chunk_ids")
    ]
    citation_refs = (
        citation_render_trace.get("references")
        if isinstance(citation_render_trace, dict)
        else None
    )
    citation_refs = [item for item in citation_refs or [] if isinstance(item, dict)]
    citation_refs_with_support_sets = [
        item
        for item in citation_refs
        if item.get("support_set_ids") or item.get("claim_ids")
    ]
    resolved_search_api = getattr(
        resolved_configuration.search_api,
        "value",
        str(resolved_configuration.search_api),
    )

    summary = {
        "test_name": "evidence_acceptance",
        "run_id": thread_id,
        "question": question,
        "question_id": question_metadata.get("id"),
        "question_source": question_metadata.get("source"),
        "question_topic": question_metadata.get("topic"),
        "question_language": question_metadata.get("language"),
        "question_catalog": question_metadata.get("catalog_path"),
        "rag_profile": args.rag_profile,
        "resolved_rag_profile": resolved_configuration.rag_profile,
        "resolved_search_provider": resolved_search_api,
        "resolved_search_provider_chain": resolved_configuration.search_provider_chain,
        "resolved_enable_dag_research_planning": resolved_configuration.enable_dag_research_planning,
        "resolved_enable_fulltext_ingestion": resolved_configuration.enable_fulltext_ingestion,
        "resolved_enable_chunk_level_evidence": resolved_configuration.enable_chunk_level_evidence,
        "resolved_enable_claim_evidence_outline": resolved_configuration.enable_claim_evidence_outline,
        "resolved_enable_claim_bound_writer": resolved_configuration.enable_claim_bound_writer,
        "resolved_enable_citation_render_trace": resolved_configuration.enable_citation_render_trace,
        "resolved_evidence_store_path": resolved_configuration.evidence_store_path,
        "resolved_embedding_provider": resolved_configuration.embedding_provider,
        "resolved_embedding_model": resolved_configuration.embedding_model,
        "config_priority_ok": (
            resolved_configuration.rag_profile == args.rag_profile
            and resolved_search_api == args.provider
            and resolved_configuration.search_provider_chain == search_provider_chain
            and resolved_configuration.enable_dag_research_planning is True
            and resolved_configuration.enable_fulltext_ingestion is True
            and resolved_configuration.enable_chunk_level_evidence is True
            and resolved_configuration.enable_claim_evidence_outline is True
            and resolved_configuration.enable_claim_bound_writer is True
            and resolved_configuration.enable_citation_render_trace is True
            and resolved_configuration.evidence_store_path == str(evidence_db_path)
            and resolved_configuration.embedding_provider == args.embedding_provider
            and resolved_configuration.embedding_model == args.embedding_model
        ),
        "has_dag_plan": bool(final_state.get("dag_plan")),
        "dag_task_output_keys": list(dag_task_outputs.keys()),
        "retrieval_trace_exists": bool(retrieval_trace),
        "compression_trace_exists": bool(compression_trace),
        "evidence_summary_exists": bool(evidence_summary),
        "evidence_db_exists": evidence_db_path.exists(),
        "evidence_count": evidence_count,
        "document_count": document_count,
        "evidence_chunk_count": evidence_chunk_count,
        "chunk_embedding_count": chunk_embedding_count,
        "retrieval_runs_count": retrieval_runs_count,
        "compression_runs_count": compression_runs_count,
        "selected_for_writer_count": selected_for_writer_count,
        "quality_counts": quality_counts,
        "first_evidence_row_has_required_fields": bool(
            first_evidence_row
            and first_evidence_row.get("source_url")
            and first_evidence_row.get("title")
            and first_evidence_row.get("chunk_text")
            and first_evidence_row.get("summary") is not None
            and first_evidence_row.get("evidence_quality")
            and first_evidence_row.get("selected_stage")
        ),
        "tasks_with_evidence_ids": tasks_with_evidence_ids,
        "tasks_missing_evidence_ids": tasks_missing_evidence_ids,
        "retrieval_statuses": retrieval_statuses,
        "observed_search_providers": observed_search_providers,
        "allowed_search_providers": allowed_search_providers,
        "fallback_used_tasks": fallback_used_tasks,
        "observed_embedding_modes": observed_embedding_modes,
        "observed_embedding_providers": observed_embedding_providers,
        "observed_embedding_models": observed_embedding_models,
        "expected_embedding_mode": expected_embedding_mode,
        "embedding_model_matches": embedding_model_matches,
        "writer_has_evidence_ids": "[E" in final_report_input,
        "writer_has_dag_context": "[DAG_AGGREGATED_CONTEXT_BEGIN]" in final_report_input,
        "writer_has_quality_field": writer_has_quality_field,
        "writer_has_selected_stage_field": writer_has_selected_stage_field,
        "writer_has_selected_for_writer_field": writer_has_selected_for_writer_field,
        "writer_has_selected_for_writer_true": writer_has_selected_for_writer_true,
        "writer_has_score_fields": writer_has_score_fields,
        "final_report_used_dag_context": final_state.get("final_report_used_dag_context"),
        "final_report_input_source": final_state.get("final_report_input_source"),
        "artifact_json_exists": bool(artifact_payload),
        "artifact_has_evidence_fields": bool(
            artifact_payload
            and artifact_payload.get("retrieval_trace") is not None
            and artifact_payload.get("compression_trace") is not None
            and artifact_payload.get("evidence_summary") is not None
        ),
        "claim_support_sets_exists": bool(claim_support_sets),
        "claim_support_set_summary": claim_support_summary,
        "claim_support_set_count": len(support_sets),
        "support_sets_with_primary_count": len(support_sets_with_primary),
        "support_sets_with_supporting_count": len(support_sets_with_supporting),
        "writer_trace_has_claim_support_summary": bool(
            isinstance(writer_trace, dict)
            and writer_trace.get("claim_support_set_summary")
        ),
        "citation_render_trace_exists": bool(citation_render_trace),
        "citation_reference_count": len(citation_refs),
        "citation_refs_with_support_sets_count": len(citation_refs_with_support_sets),
        "artifact_path": artifact_payload.get("_artifact_path") if artifact_payload else None,
        "search_provider": args.provider,
        "embedding_provider": args.embedding_provider,
        "embedding_model": args.embedding_model,
        "final_report_length": len(str(final_state.get("final_report", ""))),
    }

    summary["passed"] = all(
        [
            summary["config_priority_ok"],
            summary["has_dag_plan"],
            summary["retrieval_trace_exists"],
            summary["compression_trace_exists"],
            summary["evidence_summary_exists"],
            summary["evidence_db_exists"],
            summary["evidence_count"] > 0,
            summary["document_count"] > 0,
            summary["evidence_chunk_count"] > 0,
            summary["chunk_embedding_count"] > 0,
            summary["retrieval_runs_count"] > 0,
            summary["compression_runs_count"] > 0,
            summary["selected_for_writer_count"] > 0,
            bool(summary["quality_counts"]),
            summary["first_evidence_row_has_required_fields"],
            not summary["tasks_missing_evidence_ids"],
            summary["writer_has_evidence_ids"],
            summary["writer_has_dag_context"],
            summary["writer_has_quality_field"],
            summary["writer_has_selected_stage_field"],
            summary["writer_has_selected_for_writer_field"],
            summary["writer_has_selected_for_writer_true"],
            summary["writer_has_score_fields"],
            summary["final_report_used_dag_context"] is True,
            summary["final_report_input_source"] == "dag",
            summary["artifact_has_evidence_fields"],
            summary["claim_support_sets_exists"],
            summary["claim_support_set_count"] > 0,
            summary["support_sets_with_primary_count"] == summary["claim_support_set_count"],
            summary["writer_trace_has_claim_support_summary"],
            summary["citation_render_trace_exists"],
            summary["citation_reference_count"] > 0,
            summary["citation_refs_with_support_sets_count"] > 0,
            all(status == "success" for status in retrieval_statuses.values()),
            all(
                provider in allowed_search_providers
                for provider in observed_search_providers
            ),
            bool(observed_embedding_modes),
            bool(observed_embedding_providers),
            bool(observed_embedding_models),
            expected_embedding_mode in observed_embedding_modes,
            args.embedding_provider in observed_embedding_providers,
            summary["embedding_model_matches"],
        ]
    )

    output_path = trace_dir / "evidence_acceptance_summary.json"
    output_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if not summary["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
