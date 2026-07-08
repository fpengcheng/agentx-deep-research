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
    os.environ["SEARCH_PROVIDER"] = "duckduckgo"
    os.environ["SEARCH_PROVIDER_FALLBACKS"] = "duckduckgo"
    os.environ["ENABLE_DAG_RESEARCH_PLANNING"] = "false"
    os.environ["EVIDENCE_DB_PATH"] = str(conflicting_db_path)
    os.environ["EMBEDDING_PROVIDER"] = "mock"
    os.environ["EMBEDDING_MODEL"] = "env-override-should-not-win"

    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    config = {
        "configurable": {
            "thread_id": f"evidence-acceptance-{uuid.uuid4()}",
            "allow_clarification": False,
            "enable_dag_research_planning": True,
            "search_provider": args.provider,
            "search_provider_fallbacks": fallbacks,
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

    final_state = await graph.ainvoke(
        {"messages": [{"role": "user", "content": question}]},
        config,
    )

    retrieval_trace = load_json(trace_dir / "retrieval_trace.json", [])
    compression_trace = load_json(trace_dir / "compression_trace.json", [])
    evidence_summary = load_json(trace_dir / "evidence_summary.json", {})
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

    summary = {
        "test_name": "evidence_acceptance",
        "question": question,
        "question_id": question_metadata.get("id"),
        "question_source": question_metadata.get("source"),
        "question_topic": question_metadata.get("topic"),
        "question_language": question_metadata.get("language"),
        "question_catalog": question_metadata.get("catalog_path"),
        "resolved_search_provider": resolved_configuration.search_provider,
        "resolved_search_provider_fallbacks": resolved_configuration.search_provider_fallbacks,
        "resolved_enable_dag_research_planning": resolved_configuration.enable_dag_research_planning,
        "resolved_evidence_store_path": resolved_configuration.evidence_store_path,
        "resolved_embedding_provider": resolved_configuration.embedding_provider,
        "resolved_embedding_model": resolved_configuration.embedding_model,
        "config_priority_ok": (
            resolved_configuration.search_provider == args.provider
            and resolved_configuration.enable_dag_research_planning is True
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
