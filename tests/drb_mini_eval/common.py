"""Helpers for running a 3-question Deep Research Bench mini-eval."""

from __future__ import annotations

import asyncio
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from open_deep_research.retrieval.query_constraints import (  # noqa: E402
    NON_JOURNAL_DOMAINS,
    requires_peer_reviewed_journal_sources,
)

DEFAULT_BASE_DIR = REPO_ROOT / "data" / "eval_results" / "drb_mini_eval"
SELECTED_QUESTIONS_PATH = Path(__file__).with_name("selected_questions.jsonl")

OFFICIAL_RAW_BASE = "https://raw.githubusercontent.com/Ayanami0730/deep_research_bench/main"
OFFICIAL_DATA_BASE = "https://raw.githubusercontent.com/Ayanami0730/deep_research_bench/refs/heads/main/data"
OFFICIAL_VENDOR_OVERRIDE_DIR = Path(__file__).with_name("vendor_overrides")
OFFICIAL_VENDOR_FILES = {
    "deepresearch_bench_race.py": f"{OFFICIAL_RAW_BASE}/deepresearch_bench_race.py",
    "utils/api.py": f"{OFFICIAL_RAW_BASE}/utils/api.py",
    "utils/extract.py": f"{OFFICIAL_RAW_BASE}/utils/extract.py",
    "utils/deduplicate.py": f"{OFFICIAL_RAW_BASE}/utils/deduplicate.py",
    "utils/scrape.py": f"{OFFICIAL_RAW_BASE}/utils/scrape.py",
    "utils/validate.py": f"{OFFICIAL_RAW_BASE}/utils/validate.py",
    "utils/stat.py": f"{OFFICIAL_RAW_BASE}/utils/stat.py",
    "utils/io_utils.py": f"{OFFICIAL_RAW_BASE}/utils/io_utils.py",
    "utils/clean_article.py": f"{OFFICIAL_RAW_BASE}/utils/clean_article.py",
    "utils/score_calculator.py": f"{OFFICIAL_RAW_BASE}/utils/score_calculator.py",
    "utils/json_extractor.py": f"{OFFICIAL_RAW_BASE}/utils/json_extractor.py",
    "prompt/clean_prompt.py": f"{OFFICIAL_RAW_BASE}/prompt/clean_prompt.py",
    "prompt/criteria_prompt_zh.py": f"{OFFICIAL_RAW_BASE}/prompt/criteria_prompt_zh.py",
    "prompt/criteria_prompt_en.py": f"{OFFICIAL_RAW_BASE}/prompt/criteria_prompt_en.py",
    "prompt/score_prompt_zh.py": f"{OFFICIAL_RAW_BASE}/prompt/score_prompt_zh.py",
    "prompt/score_prompt_en.py": f"{OFFICIAL_RAW_BASE}/prompt/score_prompt_en.py",
}
OFFICIAL_DATA_FILES = {
    "query.jsonl": f"{OFFICIAL_DATA_BASE}/prompt_data/query.jsonl",
    "criteria.jsonl": f"{OFFICIAL_DATA_BASE}/criteria_data/criteria.jsonl",
    "reference.jsonl": f"{OFFICIAL_DATA_BASE}/test_data/cleaned_data/reference.jsonl",
}
SECRET_LIKE_PATTERN = re.compile(r"(?<![A-Za-z])sk-[^\s,;:()\]\[{}<>\"']+")
URL_PATTERN = re.compile(r"https?://[^\s)\]]+")


def load_selected_questions() -> list[dict[str, Any]]:
    return load_jsonl(SELECTED_QUESTIONS_PATH)


def sanitize_name(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in value.strip())
    cleaned = cleaned.strip("-")
    return cleaned or "drb-mini-eval"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_config_overrides(config_file: Path | None) -> dict[str, Any]:
    if config_file is None:
        return {}
    with config_file.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Config override file must contain a JSON object.")
    return data


def _redact_sensitive_config(value: Any) -> Any:
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(
                marker in lowered
                for marker in ("api_key", "token", "secret", "password", "credential")
            ):
                redacted[key] = "***REDACTED***" if item else item
            else:
                redacted[key] = _redact_sensitive_config(item)
        return redacted
    if isinstance(value, list):
        return [_redact_sensitive_config(item) for item in value]
    return value


def _redact_secret_like_strings(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _redact_secret_like_strings(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_secret_like_strings(item) for item in value]
    if isinstance(value, str):
        return SECRET_LIKE_PATTERN.sub("***REDACTED_SECRET***", value)
    return value


def run_command(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, check=True)


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return
    headers = {"User-Agent": "open-deep-research-mini-eval/1.0"}
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            request = Request(url, headers=headers)
            with urlopen(request, timeout=30) as response:
                dest.write_bytes(response.read())
            return
        except (TimeoutError, URLError, OSError) as exc:
            last_error = exc
            if dest.exists():
                dest.unlink()
            if attempt < 3:
                time.sleep(1 + attempt)

    cmd = [
        "curl",
        "-fsSL",
        "--retry",
        "2",
        "--retry-all-errors",
        "--connect-timeout",
        "20",
        url,
        "-o",
        str(dest),
    ]
    try:
        run_command(cmd)
    except subprocess.CalledProcessError as exc:
        if dest.exists():
            dest.unlink()
        raise RuntimeError(f"Failed to download {url}") from last_error or exc


def ensure_official_vendor(base_dir: Path) -> Path:
    vendor_root = base_dir / "vendor" / "official_drb"
    vendor_root.mkdir(parents=True, exist_ok=True)
    for relative_path, url in OFFICIAL_VENDOR_FILES.items():
        download_file(url, vendor_root / relative_path)
    for override_path in OFFICIAL_VENDOR_OVERRIDE_DIR.rglob("*"):
        if not override_path.is_file():
            continue
        if "__pycache__" in override_path.parts or override_path.suffix == ".pyc":
            continue
        relative_path = override_path.relative_to(OFFICIAL_VENDOR_OVERRIDE_DIR)
        destination = vendor_root / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(override_path.read_text(encoding="utf-8"), encoding="utf-8")

    utils_init = vendor_root / "utils" / "__init__.py"
    if not utils_init.exists():
        utils_init.write_text("from .io_utils import load_jsonl\n", encoding="utf-8")
    prompt_init = vendor_root / "prompt" / "__init__.py"
    if not prompt_init.exists():
        prompt_init.write_text("", encoding="utf-8")
    return vendor_root


def ensure_official_data_cache(base_dir: Path) -> dict[str, Path]:
    cache_dir = base_dir / "vendor" / "official_data_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = {}
    for filename, url in OFFICIAL_DATA_FILES.items():
        dest = cache_dir / filename
        download_file(url, dest)
        cached[filename] = dest
    return cached


def get_experiment_paths(base_dir: Path, experiment_name: str) -> dict[str, Path]:
    experiment_dir = base_dir / sanitize_name(experiment_name)
    return {
        "base_dir": base_dir,
        "experiment_dir": experiment_dir,
        "subset_dir": experiment_dir / "subset",
        "runs_dir": experiment_dir / "runs",
        "raw_dir": experiment_dir / "raw_data",
        "reports_dir": experiment_dir / "reports",
        "official_workspace": experiment_dir / "official_workspace",
    }


def build_official_subset(base_dir: Path, experiment_name: str) -> dict[str, Path]:
    paths = get_experiment_paths(base_dir, experiment_name)
    selected = load_selected_questions()
    selected_ids = {int(item["original_id"]) for item in selected}
    cached = ensure_official_data_cache(base_dir)

    official_queries = load_jsonl(cached["query.jsonl"])
    official_criteria = load_jsonl(cached["criteria.jsonl"])
    official_reference = load_jsonl(cached["reference.jsonl"])

    query_rows = [row for row in official_queries if int(row.get("id")) in selected_ids]
    criteria_rows = [row for row in official_criteria if int(row.get("id")) in selected_ids]
    reference_rows = [row for row in official_reference if int(row.get("id")) in selected_ids]

    if len(query_rows) != len(selected_ids):
        raise RuntimeError(f"Expected {len(selected_ids)} query rows, found {len(query_rows)}")
    if len(criteria_rows) != len(selected_ids):
        raise RuntimeError(f"Expected {len(selected_ids)} criteria rows, found {len(criteria_rows)}")
    if len(reference_rows) != len(selected_ids):
        raise RuntimeError(f"Expected {len(selected_ids)} reference rows, found {len(reference_rows)}")

    query_rows.sort(key=lambda row: int(row["id"]))
    criteria_rows.sort(key=lambda row: int(row["id"]))
    reference_rows.sort(key=lambda row: int(row["id"]))

    write_jsonl(paths["subset_dir"] / "query.jsonl", query_rows)
    write_jsonl(paths["subset_dir"] / "criteria.jsonl", criteria_rows)
    write_jsonl(paths["subset_dir"] / "reference.jsonl", reference_rows)
    write_jsonl(paths["subset_dir"] / "selected_questions.jsonl", selected)

    workspace = paths["official_workspace"]
    write_jsonl(workspace / "data" / "prompt_data" / "query.jsonl", query_rows)
    write_jsonl(workspace / "data" / "criteria_data" / "criteria.jsonl", criteria_rows)
    write_jsonl(workspace / "data" / "test_data" / "cleaned_data" / "reference.jsonl", reference_rows)

    return paths


def _resolved_config_snapshot(config: dict[str, Any]) -> dict[str, Any]:
    from open_deep_research.configuration import Configuration

    snapshot = Configuration.from_runnable_config(config).model_dump(mode="json")
    return _redact_sensitive_config(snapshot)


def _resolve_question_trace_dir(
    paths: dict[str, Path],
    selected_id: str,
    thread_id: str,
    configurable: dict[str, Any],
) -> str:
    configured = configurable.get("dag_trace_dir")
    if configured:
        trace_template = str(configured)
        if "{question_id}" in trace_template or "{thread_id}" in trace_template:
            return trace_template.format(question_id=selected_id, thread_id=thread_id)
        return str(Path(trace_template) / selected_id)
    return str(paths["runs_dir"] / "traces" / selected_id)


def _resolve_question_evidence_store_path(trace_dir: str) -> str:
    """Place mini-eval evidence beside the question trace to avoid cross-run bleed."""

    return str(Path(trace_dir) / "evidence.db")


def _load_resumable_success_rows(paths: dict[str, Path]) -> dict[str, dict[str, Any]]:
    """Load prior successful agent rows that are safe to reuse on resume."""

    resumable: dict[str, dict[str, Any]] = {}
    for row in load_jsonl(paths["runs_dir"] / "results.jsonl"):
        question_id = row.get("id")
        if question_id and row.get("success"):
            resumed_row = dict(row)
            resumed_row["resumed"] = True
            resumable[str(question_id)] = resumed_row
    return resumable


def _run_manifest_exists(row: dict[str, Any]) -> bool:
    manifest_path = row.get("run_manifest_path")
    if manifest_path:
        return Path(manifest_path).exists()
    trace_dir = row.get("trace_dir")
    return bool(trace_dir) and (Path(trace_dir) / "run_manifest.json").exists()


def _agent_success_blocker(
    *,
    final_report: str,
    trace_dir: str | Path | None,
    config_snapshot: dict[str, Any],
) -> str | None:
    """Return a concrete failure reason when a non-empty report is not auditable."""

    if not final_report:
        return "No final_report returned"
    if final_report.startswith("Error generating final report"):
        return final_report

    if not config_snapshot.get("enable_dag_research_planning"):
        return None

    trace_path = Path(trace_dir or "")
    dag_issues = _load_json_file(trace_path / "dag_issues.json") or []
    if isinstance(dag_issues, list):
        issue_types = {
            str(issue.get("type") or "")
            for issue in dag_issues
            if isinstance(issue, dict)
        }
        if "dag_supervisor_fallback" in issue_types:
            return "dag_supervisor_fallback_before_research"

    if not (trace_path / "dag_plan.json").exists():
        return "dag_plan_missing_for_dag_enabled_run"

    if _requires_fulltext_rag_trace(config_snapshot):
        evidence_store_path = Path(
            str(
                config_snapshot.get("evidence_store_path")
                or trace_path / "evidence.db"
            )
        )
        counts = _load_evidence_store_counts(evidence_store_path)
        if not counts:
            return "fulltext_evidence_store_missing_for_fulltext_run"
        if int(counts.get("documents") or 0) <= 0:
            return "fulltext_documents_missing_for_fulltext_run"
        if int(counts.get("evidence_chunks") or 0) <= 0:
            return "evidence_chunks_missing_for_fulltext_run"
        if int(counts.get("retrieval_events") or 0) <= 0:
            return "retrieval_events_missing_for_fulltext_run"

    if _requires_claim_bound_artifacts(config_snapshot):
        for artifact_name in (
            "coverage_evidence_pack.json",
            "claim_evidence_outline.json",
            "citation_render_trace.json",
        ):
            if not (trace_path / artifact_name).exists():
                return f"{artifact_name}_missing_for_claim_bound_run"
        content_blocker = _claim_bound_artifact_content_blocker(trace_path)
        if content_blocker:
            return content_blocker

    if _requires_claim_verifier_trace(config_snapshot):
        evidence_store_path = Path(
            str(
                config_snapshot.get("evidence_store_path")
                or trace_path / "evidence.db"
            )
        )
        counts = _load_evidence_store_counts(evidence_store_path)
        if not counts:
            return "claim_verifier_evidence_store_missing_for_verified_run"
        for artifact_name in (
            "claims.json",
            "claim_evidence_bindings.json",
            "red_blue_audit.json",
            "coverage_claim_alignment_trace.json",
        ):
            if not (trace_path / artifact_name).exists():
                return f"{artifact_name}_missing_for_claim_verifier_run"
        if int(counts.get("claims") or 0) <= 0:
            return "claim_records_missing_for_claim_verifier_run"
        if int(counts.get("claim_supports") or 0) <= 0:
            return "claim_support_records_missing_for_claim_verifier_run"
        alignment_trace = _load_json_file(
            trace_path / "coverage_claim_alignment_trace.json"
        )
        if (
            _requires_strict_coverage_claim_alignment(config_snapshot)
            and int((alignment_trace or {}).get("coverage_claim_gap_count") or 0) > 0
        ):
            return "coverage_claim_alignment_gaps_for_claim_verifier_run"

    return None


def _can_resume_agent_row(
    prior_row: dict[str, Any],
    expected_row: dict[str, Any],
) -> bool:
    """Return true only when a previous success matches the current run contract."""

    if not prior_row.get("success") or not prior_row.get("final_report"):
        return False
    if _agent_success_blocker(
        final_report=str(prior_row.get("final_report") or ""),
        trace_dir=prior_row.get("trace_dir"),
        config_snapshot=prior_row.get("config") or {},
    ):
        return False
    if not _run_manifest_exists(prior_row):
        return False
    for field in ("id", "official_id", "prompt", "thread_id", "trace_dir"):
        if prior_row.get(field) != expected_row.get(field):
            return False
    return prior_row.get("config") == expected_row.get("config")


def _filter_tasks_by_question_ids(
    tasks: list[dict[str, Any]],
    question_ids: list[str] | None,
) -> list[dict[str, Any]]:
    """Filter official query rows by fixed mini-eval question ids."""

    if not question_ids:
        return tasks
    selected = load_selected_questions()
    selected_ids = {item["id"] for item in selected}
    allowed_question_ids = set(question_ids)
    unknown_ids = allowed_question_ids - selected_ids
    if unknown_ids:
        raise ValueError(
            "Unknown DRB mini-eval question ids: "
            + ", ".join(sorted(unknown_ids))
        )
    allowed_official_ids = {
        int(item["original_id"])
        for item in selected
        if item["id"] in allowed_question_ids
    }
    return [task for task in tasks if int(task["id"]) in allowed_official_ids]


async def _run_agent_async(
    base_dir: Path,
    experiment_name: str,
    config_file: Path | None = None,
    agent_timeout_seconds: int | None = None,
    resume_agent: bool = False,
    question_ids: list[str] | None = None,
) -> dict[str, Any]:
    load_dotenv(REPO_ROOT / ".env")
    paths = build_official_subset(base_dir, experiment_name)
    tasks = load_jsonl(paths["subset_dir"] / "query.jsonl")
    selected_map = {int(item["original_id"]): item for item in load_selected_questions()}
    tasks = _filter_tasks_by_question_ids(tasks, question_ids)
    config_overrides = load_config_overrides(config_file)
    override_configurable = config_overrides.get("configurable", {})
    if override_configurable and not isinstance(override_configurable, dict):
        raise ValueError("'configurable' in config override file must be a JSON object.")

    graph = None
    results: list[dict[str, Any]] = []
    resumable_rows = _load_resumable_success_rows(paths) if resume_agent else {}

    for task in tasks:
        started_at_epoch = time.time()
        started_at = datetime.fromtimestamp(
            started_at_epoch,
            UTC,
        ).isoformat()
        official_id = int(task["id"])
        selected = selected_map[official_id]
        thread_id = f"{sanitize_name(experiment_name)}-{selected['id']}"
        configurable = dict(override_configurable)
        configurable.update(
            {
                "thread_id": thread_id,
                "allow_clarification": False,
            }
        )
        configurable["dag_trace_dir"] = _resolve_question_trace_dir(
            paths,
            selected["id"],
            thread_id,
            configurable,
        )
        configurable.setdefault(
            "evidence_store_path",
            _resolve_question_evidence_store_path(configurable["dag_trace_dir"]),
        )
        config = {"configurable": configurable}
        config_snapshot = _resolved_config_snapshot(config)
        row = {
            "id": selected["id"],
            "official_id": official_id,
            "source": selected["source"],
            "topic": selected["topic"],
            "language": selected["language"],
            "query": selected["query"],
            "prompt": task["prompt"],
            "thread_id": thread_id,
            "success": False,
            "final_report": "",
            "error": None,
            "started_at": started_at,
            "finished_at": None,
            "duration_seconds": None,
            "trace_dir": configurable["dag_trace_dir"],
            "run_manifest_path": str(
                Path(configurable["dag_trace_dir"]) / "run_manifest.json"
            ),
            "config": config_snapshot,
        }
        if selected["id"] in resumable_rows and _can_resume_agent_row(
            resumable_rows[selected["id"]],
            row,
        ):
            results.append(resumable_rows[selected["id"]])
            _write_agent_run_outputs(
                paths=paths,
                results=results,
                experiment_name=experiment_name,
                config_file=config_file,
            )
            continue
        try:
            if graph is None:
                from langgraph.checkpoint.memory import MemorySaver

                from open_deep_research.deep_researcher import deep_researcher_builder

                graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
            invocation = graph.ainvoke(
                {"messages": [{"role": "user", "content": task["prompt"]}]},
                config,
            )
            if agent_timeout_seconds and agent_timeout_seconds > 0:
                final_state = await asyncio.wait_for(
                    invocation,
                    timeout=agent_timeout_seconds,
                )
            else:
                final_state = await invocation
            final_report = final_state.get("final_report") or ""
            row["final_report"] = final_report
            success_blocker = _agent_success_blocker(
                final_report=final_report,
                trace_dir=row.get("trace_dir"),
                config_snapshot=config_snapshot,
            )
            if success_blocker is None:
                row["success"] = True
            else:
                row["error"] = success_blocker
        except TimeoutError:
            row["error"] = f"agent_timeout_after_{agent_timeout_seconds}s"
            row["timed_out"] = True
        except Exception as exc:
            row["error"] = str(exc)
        finally:
            finished_at_epoch = time.time()
            row["finished_at"] = datetime.fromtimestamp(
                finished_at_epoch,
                UTC,
            ).isoformat()
            row["duration_seconds"] = round(finished_at_epoch - started_at_epoch, 3)
        results.append(row)
        _write_agent_run_outputs(
            paths=paths,
            results=results,
            experiment_name=experiment_name,
            config_file=config_file,
        )

    summary = _write_agent_run_outputs(
        paths=paths,
        results=results,
        experiment_name=experiment_name,
        config_file=config_file,
    )
    return {"paths": paths, "results": results, "summary": summary}


def _write_agent_run_outputs(
    *,
    paths: dict[str, Path],
    results: list[dict[str, Any]],
    experiment_name: str,
    config_file: Path | None = None,
) -> dict[str, Any]:
    """Persist partial agent-run rows so interrupted mini-evals remain auditable."""

    safe_results = [_redact_secret_like_strings(row) for row in results]
    write_jsonl(paths["runs_dir"] / "results.jsonl", safe_results)
    summary = {
        "experiment_name": sanitize_name(experiment_name),
        "question_count": len(results),
        "success_count": len([row for row in results if row["success"]]),
        "failure_count": len([row for row in results if not row["success"]]),
        "config_file": str(config_file) if config_file else None,
    }
    (paths["runs_dir"] / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    eval_artifacts = write_eval_v2_artifacts(paths)
    summary["eval_v2"] = {key: str(value) for key, value in eval_artifacts.items()}
    return summary


def run_agent_for_subset(
    base_dir: Path,
    experiment_name: str,
    config_file: Path | None = None,
    agent_timeout_seconds: int | None = None,
    resume_agent: bool = False,
    question_ids: list[str] | None = None,
) -> dict[str, Any]:
    return asyncio.run(
        _run_agent_async(
            base_dir,
            experiment_name,
            config_file,
            agent_timeout_seconds=agent_timeout_seconds,
            resume_agent=resume_agent,
            question_ids=question_ids,
        )
    )


def export_raw_data(base_dir: Path, experiment_name: str, model_name: str) -> dict[str, Path]:
    paths = get_experiment_paths(base_dir, experiment_name)
    results_path = paths["runs_dir"] / "results.jsonl"
    if not results_path.exists():
        raise FileNotFoundError(f"Run results not found: {results_path}")

    rows = load_jsonl(results_path)
    exported = [
        {
            "id": row["official_id"],
            "prompt": row["prompt"],
            "article": row["final_report"] if row["success"] else f"Run failed: {row['error']}",
        }
        for row in rows
    ]
    raw_output_path = paths["raw_dir"] / f"{model_name}.jsonl"
    write_jsonl(raw_output_path, exported)

    workspace_raw_path = (
        paths["official_workspace"] / "data" / "test_data" / "raw_data" / f"{model_name}.jsonl"
    )
    write_jsonl(workspace_raw_path, exported)
    return {"raw_output_path": raw_output_path, "workspace_raw_path": workspace_raw_path}


def parse_metrics_file(path: Path) -> dict[str, float]:
    metrics: dict[str, float] = {}
    if not path.exists():
        return metrics
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            try:
                metrics[key.strip()] = float(value.strip())
            except ValueError:
                continue
    return metrics


def _load_json_file(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_evidence_store_counts(path: Path) -> dict[str, int]:
    """Return auditable fulltext/chunk trace counts from an evidence store."""

    if not path.exists():
        return {}
    table_map = {
        "evidence": "evidence",
        "documents": "documents",
        "evidence_chunks": "evidence_chunks",
        "retrieval_events": "retrieval_events",
        "chunk_scores": "chunk_scores",
        "claims": "claims",
        "claim_supports": "claim_support",
    }
    counts: dict[str, int] = {}
    try:
        with sqlite3.connect(path) as connection:
            for output_key, table_name in table_map.items():
                try:
                    row = connection.execute(
                        f"SELECT COUNT(*) AS count FROM {table_name}"
                    ).fetchone()
                except sqlite3.DatabaseError:
                    counts[output_key] = 0
                    continue
                counts[output_key] = int(row[0] or 0) if row else 0
    except sqlite3.DatabaseError:
        return {}
    return counts


def _requires_fulltext_rag_trace(config_snapshot: dict[str, Any]) -> bool:
    profile = str(config_snapshot.get("rag_profile") or "")
    return bool(
        config_snapshot.get("enable_fulltext_ingestion")
        or profile.startswith("dag_fulltext")
    )


def _requires_claim_bound_artifacts(config_snapshot: dict[str, Any]) -> bool:
    return bool(
        config_snapshot.get("enable_claim_bound_writer")
        or config_snapshot.get("enable_claim_evidence_outline")
        or config_snapshot.get("enable_citation_render_trace")
    )


def _requires_claim_verifier_trace(config_snapshot: dict[str, Any]) -> bool:
    red_blue_mode = str(config_snapshot.get("red_blue_mode") or "off").lower()
    return bool(
        config_snapshot.get("enable_claim_level_verifier")
        or config_snapshot.get("red_blue_enabled")
        or red_blue_mode not in {"", "off", "none", "false"}
    )


def _requires_strict_coverage_claim_alignment(
    config_snapshot: dict[str, Any],
) -> bool:
    red_blue_mode = str(config_snapshot.get("red_blue_mode") or "").lower()
    return bool(
        red_blue_mode == "full"
        or config_snapshot.get("red_blue_enable_iterative_retrieval")
    )


def _claim_bound_artifact_content_blocker(trace_path: Path) -> str | None:
    coverage_pack = _load_json_file(trace_path / "coverage_evidence_pack.json")
    packs = coverage_pack if isinstance(coverage_pack, list) else []
    top_evidence_count = sum(
        len(pack.get("top_evidence") or [])
        for pack in packs
        if isinstance(pack, dict)
    )
    if top_evidence_count <= 0:
        return "coverage_evidence_pack_empty_for_claim_bound_run"

    claim_outline = _load_json_file(trace_path / "claim_evidence_outline.json")
    outline_items = (
        claim_outline.get("items")
        if isinstance(claim_outline, dict)
        else None
    )
    if not isinstance(outline_items, list) or len(outline_items) <= 0:
        return "claim_evidence_outline_empty_for_claim_bound_run"
    return None


def _load_red_blue_audit(trace_dir: Path, run_manifest: dict[str, Any] | None) -> Any:
    trace_audit = _load_json_file(trace_dir / "red_blue_audit.json")
    if trace_audit is not None:
        return trace_audit
    artifact_dir = ((run_manifest or {}).get("extra") or {}).get("red_blue_artifact_dir")
    if artifact_dir:
        return _load_json_file(Path(str(artifact_dir)) / "red_blue_audit.json")
    return None


def _count_coverage_statuses(coverage_trace: dict[str, Any] | None) -> dict[str, int]:
    counts = {"covered": 0, "weak": 0, "missing": 0, "contradicted": 0}
    for item in (coverage_trace or {}).get("items", []):
        status = str(item.get("status", "")).lower()
        if status in counts:
            counts[status] += 1
    return counts


def _count_dag_supervisor_fallbacks(trace_dir: Path) -> int:
    dag_issues = _load_json_file(trace_dir / "dag_issues.json") or []
    if not isinstance(dag_issues, list):
        return 0
    return len(
        [
            issue
            for issue in dag_issues
            if isinstance(issue, dict)
            and issue.get("type") == "dag_supervisor_fallback"
        ]
    )


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator


def _source_constraint_violations(row: dict[str, Any]) -> tuple[str, list[str]]:
    """Find final-report URLs that violate explicit source restrictions."""

    prompt = str(row.get("prompt") or "")
    final_report = str(row.get("final_report") or "")
    if not requires_peer_reviewed_journal_sources(prompt):
        return "none", []

    violations: list[str] = []
    for url in sorted(set(URL_PATTERN.findall(final_report))):
        hostname = urlparse(url).netloc.lower()
        if any(domain in hostname for domain in NON_JOURNAL_DOMAINS):
            violations.append(url)
    return "peer_reviewed_journal_articles", violations


def _collect_question_eval_row(row: dict[str, Any]) -> dict[str, Any]:
    trace_dir = Path(row.get("trace_dir") or "")
    coverage_trace = _load_json_file(trace_dir / "coverage_trace.json")
    retrieval_trace = _load_json_file(trace_dir / "retrieval_trace.json") or []
    provider_errors = _load_json_file(trace_dir / "provider_error_trace.json") or []
    fallback_trace = _load_json_file(trace_dir / "fallback_trace.json") or []
    run_manifest = _load_json_file(trace_dir / "run_manifest.json")
    dag_supervisor_fallback_count = _count_dag_supervisor_fallbacks(trace_dir)
    red_blue_audit = _load_red_blue_audit(trace_dir, run_manifest)
    coverage_claim_alignment_trace = _load_json_file(
        trace_dir / "coverage_claim_alignment_trace.json"
    ) or {}
    budget_trace = _load_json_file(trace_dir / "budget_trace.json") or {}
    gap_repair_summary = _load_json_file(trace_dir / "gap_repair_summary.json") or {}
    model_usage_trace = _load_json_file(trace_dir / "model_usage_trace.json") or {}
    rag_metrics = _load_json_file(trace_dir / "rag_metrics.json") or {}
    config_snapshot = (row.get("config") or {}) if isinstance(row.get("config"), dict) else {}
    evidence_store_path = Path(
        str(config_snapshot.get("evidence_store_path") or trace_dir / "evidence.db")
    )
    evidence_store_counts = _load_evidence_store_counts(evidence_store_path)
    coverage_counts = _count_coverage_statuses(coverage_trace)
    budget_policy = budget_trace.get("budget_policy") or {}
    observed_usage = budget_trace.get("observed_usage") or {}
    duration_seconds = _coerce_float(row.get("duration_seconds"))
    dag_global_timeout = _coerce_float(budget_policy.get("dag_global_timeout"))
    final_report_timeout = _coerce_float(
        (row.get("config") or {}).get("final_report_timeout_seconds")
    )
    if dag_global_timeout is not None and final_report_timeout is not None:
        latency_budget_seconds = dag_global_timeout + final_report_timeout
    else:
        latency_budget_seconds = dag_global_timeout
    if duration_seconds is None or latency_budget_seconds is None:
        latency_budget_status = "unknown"
    elif duration_seconds <= latency_budget_seconds:
        latency_budget_status = "within_budget"
    else:
        latency_budget_status = "over_budget"
    total_tasks = int(observed_usage.get("total_tasks") or 0)
    max_dag_tasks = int(budget_policy.get("max_dag_tasks") or 0)
    retry_count = int(observed_usage.get("retry_count") or 0)
    max_retry_count = int(observed_usage.get("max_retry_count") or 0)
    max_task_retries = int(budget_policy.get("max_task_retries") or 0)
    active_search_tasks = [
        item
        for item in retrieval_trace
        if item.get("task_type") != "synthesis"
        and item.get("provider")
        not in {"evidence_memory", "internal_synthesis", "local_mock", None}
    ]
    active_search_success_tasks = [
        item
        for item in active_search_tasks
        if item.get("retrieval_status") in {"success", "partial"}
        and int(item.get("effective_source_count") or item.get("source_count") or 0) > 0
    ]
    usage_totals = model_usage_trace.get("totals") or {}
    model_usage_available = bool(usage_totals.get("usage_available"))
    model_total_tokens = usage_totals.get("total_tokens")
    try:
        model_total_tokens = int(model_total_tokens)
    except (TypeError, ValueError):
        model_total_tokens = None
    cost_info = model_usage_trace.get("cost") or {}
    cost_tracking_status = str(
        cost_info.get("status")
        or (
            "token_usage_recorded_no_price"
            if model_usage_available
            else "usage_not_reported_by_provider"
            if model_usage_trace
            else "not_instrumented"
        )
    )
    red_blue_summary = (red_blue_audit or {}).get("summary") or {}
    red_blue_total_claims = int(red_blue_summary.get("total_claims") or 0)
    red_blue_unsupported_claims = int(
        red_blue_summary.get("unsupported_claims") or 0
    )
    red_blue_unsupported_claim_rate = _coerce_float(
        red_blue_summary.get("unsupported_claim_rate")
    )
    failed_retrieval_tasks = [
        item.get("task_id")
        for item in retrieval_trace
        if item.get("retrieval_status") == "failed"
        and item.get("task_type") != "synthesis"
        and item.get("task_id") != "T_SYN"
    ]
    mock_provider_tasks = [
        item.get("task_id")
        for item in retrieval_trace
        if item.get("provider") == "local_mock"
    ]
    fallback_used_tasks = [
        item.get("task_id")
        for item in retrieval_trace
        if item.get("fallback_used")
    ]
    truncated_query_tasks = [
        item.get("task_id")
        for item in retrieval_trace
        if item.get("query_was_truncated")
    ]
    source_constraint, source_constraint_violation_urls = (
        _source_constraint_violations(row)
    )

    return {
        "id": row.get("id"),
        "official_id": row.get("official_id"),
        "success": bool(row.get("success")),
        "error": row.get("error"),
        "trace_dir": str(trace_dir),
        "run_manifest_status": "present" if run_manifest is not None else "missing",
        "duration_seconds": duration_seconds,
        "timed_out": bool(row.get("timed_out")),
        "latency_budget_status": latency_budget_status,
        "dag_global_timeout_seconds": dag_global_timeout,
        "latency_budget_seconds": latency_budget_seconds,
        "budget_total_tasks": total_tasks,
        "budget_success_tasks": int(observed_usage.get("success_tasks") or 0),
        "budget_retry_count": retry_count,
        "budget_issue_count": int(observed_usage.get("issue_count") or 0),
        "budget_forced_synthesis_tasks": int(
            observed_usage.get("forced_synthesis_tasks") or 0
        ),
        "budget_within_task_limit": (
            None if max_dag_tasks <= 0 else total_tasks <= max_dag_tasks
        ),
        "budget_within_retry_limit": (
            None if max_task_retries < 0 else max_retry_count <= max_task_retries
        ),
        "active_search_task_count": len(active_search_tasks),
        "active_search_success_count": len(active_search_success_tasks),
        "active_search_success_rate": _safe_rate(
            len(active_search_success_tasks),
            len(active_search_tasks),
        ),
        "gap_repairs_attempted": int(
            gap_repair_summary.get("attempted_repairs") or 0
        ),
        "gap_repairs_successful": int(
            gap_repair_summary.get("successful_repairs") or 0
        ),
        "gap_repair_new_evidence_count": int(
            gap_repair_summary.get("new_evidence_count") or 0
        ),
        "model_usage_trace_status": "present" if model_usage_trace else "missing",
        "model_usage_available": model_usage_available,
        "model_total_tokens": model_total_tokens,
        "cost_tracking_status": cost_tracking_status,
        "red_blue_audit_status": "present" if red_blue_audit else "missing",
        "red_blue_total_claims": red_blue_total_claims,
        "red_blue_unsupported_claims": red_blue_unsupported_claims,
        "red_blue_unsupported_claim_rate": red_blue_unsupported_claim_rate,
        "coverage_claim_alignment_status": (
            "present" if coverage_claim_alignment_trace else "missing"
        ),
        "coverage_claim_gap_count": int(
            coverage_claim_alignment_trace.get("coverage_claim_gap_count") or 0
        ),
        "coverage_claim_supported_count": int(
            coverage_claim_alignment_trace.get("claim_supported_coverage_count") or 0
        ),
        "coverage_status_counts": coverage_counts,
        "high_priority_gaps": (coverage_trace or {}).get("high_priority_gaps", []),
        "failed_retrieval_tasks": failed_retrieval_tasks,
        "mock_provider_tasks": mock_provider_tasks,
        "fallback_used_tasks": fallback_used_tasks,
        "truncated_query_tasks": truncated_query_tasks,
        "source_constraint": source_constraint,
        "source_constraint_violation_urls": source_constraint_violation_urls,
        "source_constraint_violation_count": len(source_constraint_violation_urls),
        "provider_error_count": len(provider_errors),
        "fallback_count": len(fallback_trace),
        "dag_supervisor_fallback_count": dag_supervisor_fallback_count,
        "rag_metrics_status": "present" if rag_metrics else "missing",
        "rag_claim_support_rate": _coerce_float(rag_metrics.get("claim_support_rate")),
        "rag_unsupported_claim_rate": _coerce_float(
            rag_metrics.get("unsupported_claim_rate")
        ),
        "rag_citation_validity_rate": _coerce_float(
            rag_metrics.get("citation_validity_rate")
        ),
        "rag_source_compliance_rate": _coerce_float(
            rag_metrics.get("source_compliance_rate")
        ),
        "rag_task_evidence_precision": _coerce_float(
            rag_metrics.get("task_evidence_precision")
        ),
        "rag_retrieval_event_count": _coerce_float(
            rag_metrics.get("retrieval_event_count")
        ),
        "rag_embedding_call_count": _coerce_float(
            rag_metrics.get("embedding_call_count")
        ),
        "rag_llm_call_count": _coerce_float(rag_metrics.get("llm_call_count")),
        "requires_fulltext_rag_trace": _requires_fulltext_rag_trace(config_snapshot),
        "requires_claim_bound_artifacts": _requires_claim_bound_artifacts(
            config_snapshot
        ),
        "requires_claim_verifier_trace": _requires_claim_verifier_trace(
            config_snapshot
        ),
        "evidence_store_path": str(evidence_store_path),
        "evidence_store_status": (
            "present" if evidence_store_counts else "missing_or_unreadable"
        ),
        "evidence_store_counts": evidence_store_counts,
        "evidence_store_document_count": int(
            evidence_store_counts.get("documents") or 0
        ),
        "evidence_store_chunk_count": int(
            evidence_store_counts.get("evidence_chunks") or 0
        ),
        "evidence_store_retrieval_event_count": int(
            evidence_store_counts.get("retrieval_events") or 0
        ),
        "evidence_store_chunk_score_count": int(
            evidence_store_counts.get("chunk_scores") or 0
        ),
        "evidence_store_claim_count": int(
            evidence_store_counts.get("claims") or 0
        ),
        "evidence_store_claim_support_count": int(
            evidence_store_counts.get("claim_supports") or 0
        ),
        "fulltext_rag_trace_complete": (
            not _requires_fulltext_rag_trace(config_snapshot)
            or (
                int(evidence_store_counts.get("documents") or 0) > 0
                and int(evidence_store_counts.get("evidence_chunks") or 0) > 0
                and int(evidence_store_counts.get("retrieval_events") or 0) > 0
            )
        ),
        "claim_bound_artifacts_complete": (
            not _requires_claim_bound_artifacts(config_snapshot)
            or all(
                (trace_dir / artifact_name).exists()
                for artifact_name in (
                    "coverage_evidence_pack.json",
                    "claim_evidence_outline.json",
                    "citation_render_trace.json",
                )
            )
        ),
        "claim_verifier_trace_complete": (
            not _requires_claim_verifier_trace(config_snapshot)
            or (
                all(
                    (trace_dir / artifact_name).exists()
                    for artifact_name in (
                        "claims.json",
                        "claim_evidence_bindings.json",
                        "red_blue_audit.json",
                        "coverage_claim_alignment_trace.json",
                    )
                )
                and int(evidence_store_counts.get("claims") or 0) > 0
                and int(evidence_store_counts.get("claim_supports") or 0) > 0
                and (
                    not _requires_strict_coverage_claim_alignment(config_snapshot)
                    or int(
                        coverage_claim_alignment_trace.get("coverage_claim_gap_count")
                        or 0
                    )
                    == 0
                )
            )
        ),
    }


def _flatten_metrics(prefix: str, metrics: dict[str, float]) -> dict[str, float]:
    return {f"{prefix}_{key}": value for key, value in metrics.items()}


def _macro_average_question_metrics(
    rows: list[dict[str, Any]],
    metric_names: list[str],
) -> dict[str, float]:
    averages: dict[str, float] = {}
    for metric_name in metric_names:
        values = [
            float(row[metric_name])
            for row in rows
            if row.get(metric_name) is not None
        ]
        if values:
            averages[metric_name] = sum(values) / len(values)
    return averages


def _write_markdown(path: Path, title: str, sections: list[str]) -> None:
    path.write_text(
        "\n\n".join([f"# {title}", *sections]).strip() + "\n",
        encoding="utf-8",
    )


def _write_ablation_csv(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row.keys()))
        writer.writeheader()
        writer.writerow(row)


def write_eval_v2_artifacts(
    paths: dict[str, Path],
    official_summary: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write Evaluation v2 summary and failure-analysis artifacts."""

    reports_dir = paths["reports_dir"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    results = load_jsonl(paths["runs_dir"] / "results.jsonl")
    question_rows = [_collect_question_eval_row(row) for row in results]
    expected_ids = {"drb_008", "drb_069", "drb_072"}
    present_ids = {str(row.get("id")) for row in results}
    success_count = len([row for row in results if row.get("success")])
    coverage_gap_count = sum(
        len(row["high_priority_gaps"]) for row in question_rows
    )
    retrieval_failure_count = sum(
        len(row["failed_retrieval_tasks"]) for row in question_rows
    )
    mock_provider_count = sum(len(row["mock_provider_tasks"]) for row in question_rows)
    fallback_used_count = sum(len(row["fallback_used_tasks"]) for row in question_rows)
    truncated_query_count = sum(
        len(row["truncated_query_tasks"]) for row in question_rows
    )
    run_manifest_missing_count = len(
        [row for row in question_rows if row["run_manifest_status"] != "present"]
    )
    source_constraint_violation_count = sum(
        int(row["source_constraint_violation_count"]) for row in question_rows
    )
    dag_supervisor_fallback_count = sum(
        int(row["dag_supervisor_fallback_count"]) for row in question_rows
    )
    duration_values = [
        float(row["duration_seconds"])
        for row in question_rows
        if row["duration_seconds"] is not None
    ]
    duration_known_count = len(duration_values)
    total_duration_seconds = round(sum(duration_values), 3) if duration_values else None
    average_duration_seconds = (
        round(sum(duration_values) / len(duration_values), 3)
        if duration_values
        else None
    )
    max_duration_seconds = round(max(duration_values), 3) if duration_values else None
    timed_out_count = sum(1 for row in question_rows if row["timed_out"])
    latency_budget_overrun_count = sum(
        1 for row in question_rows if row["latency_budget_status"] == "over_budget"
    )
    latency_budget_unknown_count = sum(
        1 for row in question_rows if row["latency_budget_status"] == "unknown"
    )
    budget_issue_count = sum(int(row["budget_issue_count"]) for row in question_rows)
    budget_retry_count = sum(int(row["budget_retry_count"]) for row in question_rows)
    forced_synthesis_task_count = sum(
        int(row["budget_forced_synthesis_tasks"]) for row in question_rows
    )
    total_dag_task_count = sum(int(row["budget_total_tasks"]) for row in question_rows)
    successful_dag_task_count = sum(
        int(row["budget_success_tasks"]) for row in question_rows
    )
    task_budget_overrun_count = sum(
        1 for row in question_rows if row["budget_within_task_limit"] is False
    )
    retry_budget_overrun_count = sum(
        1 for row in question_rows if row["budget_within_retry_limit"] is False
    )
    active_search_task_count = sum(
        int(row["active_search_task_count"]) for row in question_rows
    )
    active_search_success_count = sum(
        int(row["active_search_success_count"]) for row in question_rows
    )
    gap_repairs_attempted = sum(
        int(row["gap_repairs_attempted"]) for row in question_rows
    )
    gap_repairs_successful = sum(
        int(row["gap_repairs_successful"]) for row in question_rows
    )
    gap_repair_new_evidence_count = sum(
        int(row["gap_repair_new_evidence_count"]) for row in question_rows
    )
    model_usage_trace_missing_count = sum(
        1 for row in question_rows if row["model_usage_trace_status"] != "present"
    )
    model_usage_available_count = sum(
        1 for row in question_rows if row["model_usage_available"]
    )
    model_total_token_values = [
        int(row["model_total_tokens"])
        for row in question_rows
        if row["model_total_tokens"] is not None
    ]
    model_total_tokens = (
        sum(model_total_token_values) if model_total_token_values else None
    )
    if model_usage_available_count:
        cost_tracking_status = "token_usage_recorded_no_price"
    elif model_usage_trace_missing_count < len(question_rows):
        cost_tracking_status = "usage_not_reported_by_provider"
    else:
        cost_tracking_status = "not_instrumented"
    red_blue_audit_missing_count = sum(
        1 for row in question_rows if row["red_blue_audit_status"] != "present"
    )
    red_blue_total_claims = sum(
        int(row["red_blue_total_claims"]) for row in question_rows
    )
    red_blue_unsupported_claims = sum(
        int(row["red_blue_unsupported_claims"]) for row in question_rows
    )
    unsupported_claim_rate = _safe_rate(
        red_blue_unsupported_claims,
        red_blue_total_claims,
    )
    rag_macro_metrics = _macro_average_question_metrics(
        question_rows,
        [
            "rag_claim_support_rate",
            "rag_unsupported_claim_rate",
            "rag_citation_validity_rate",
            "rag_source_compliance_rate",
            "rag_task_evidence_precision",
            "rag_retrieval_event_count",
            "rag_embedding_call_count",
            "rag_llm_call_count",
        ],
    )
    rag_metrics_present_count = sum(
        1 for row in question_rows if row["rag_metrics_status"] == "present"
    )
    fulltext_required_count = sum(
        1 for row in question_rows if row["requires_fulltext_rag_trace"]
    )
    fulltext_trace_incomplete_count = sum(
        1
        for row in question_rows
        if row["requires_fulltext_rag_trace"]
        and not row["fulltext_rag_trace_complete"]
    )
    claim_bound_required_count = sum(
        1 for row in question_rows if row["requires_claim_bound_artifacts"]
    )
    claim_bound_artifact_missing_count = sum(
        1
        for row in question_rows
        if row["requires_claim_bound_artifacts"]
        and not row["claim_bound_artifacts_complete"]
    )
    claim_verifier_required_count = sum(
        1 for row in question_rows if row["requires_claim_verifier_trace"]
    )
    claim_verifier_trace_incomplete_count = sum(
        1
        for row in question_rows
        if row["requires_claim_verifier_trace"]
        and not row["claim_verifier_trace_complete"]
    )
    coverage_claim_gap_count = sum(
        int(row["coverage_claim_gap_count"]) for row in question_rows
    )
    coverage_claim_supported_count = sum(
        int(row["coverage_claim_supported_count"]) for row in question_rows
    )
    evidence_store_document_count = sum(
        int(row["evidence_store_document_count"]) for row in question_rows
    )
    evidence_store_chunk_count = sum(
        int(row["evidence_store_chunk_count"]) for row in question_rows
    )
    evidence_store_retrieval_event_count = sum(
        int(row["evidence_store_retrieval_event_count"]) for row in question_rows
    )
    evidence_store_chunk_score_count = sum(
        int(row["evidence_store_chunk_score_count"]) for row in question_rows
    )
    evidence_store_claim_count = sum(
        int(row["evidence_store_claim_count"]) for row in question_rows
    )
    evidence_store_claim_support_count = sum(
        int(row["evidence_store_claim_support_count"]) for row in question_rows
    )

    summary = {
        "schema_version": "eval_v2_summary_v1",
        "experiment_name": paths["experiment_dir"].name,
        "question_ids": sorted(present_ids),
        "required_question_ids": sorted(expected_ids),
        "all_fixed_questions_present": expected_ids.issubset(present_ids),
        "question_count": len(results),
        "success_count": success_count,
        "failure_count": len(results) - success_count,
        "run_success_rate": success_count / len(results) if results else 0.0,
        "coverage_gap_count": coverage_gap_count,
        "retrieval_failure_count": retrieval_failure_count,
        "mock_provider_count": mock_provider_count,
        "fallback_used_count": fallback_used_count,
        "truncated_query_count": truncated_query_count,
        "run_manifest_missing_count": run_manifest_missing_count,
        "source_constraint_violation_count": source_constraint_violation_count,
        "dag_supervisor_fallback_count": dag_supervisor_fallback_count,
        "duration_known_count": duration_known_count,
        "total_duration_seconds": total_duration_seconds,
        "average_duration_seconds": average_duration_seconds,
        "max_duration_seconds": max_duration_seconds,
        "timed_out_count": timed_out_count,
        "latency_budget_overrun_count": latency_budget_overrun_count,
        "latency_budget_unknown_count": latency_budget_unknown_count,
        "budget_issue_count": budget_issue_count,
        "budget_retry_count": budget_retry_count,
        "forced_synthesis_task_count": forced_synthesis_task_count,
        "total_dag_task_count": total_dag_task_count,
        "successful_dag_task_count": successful_dag_task_count,
        "task_budget_overrun_count": task_budget_overrun_count,
        "retry_budget_overrun_count": retry_budget_overrun_count,
        "active_search_task_count": active_search_task_count,
        "active_search_success_count": active_search_success_count,
        "active_search_success_rate": _safe_rate(
            active_search_success_count,
            active_search_task_count,
        ),
        "gap_repairs_attempted": gap_repairs_attempted,
        "gap_repairs_successful": gap_repairs_successful,
        "gap_repair_success_rate": _safe_rate(
            gap_repairs_successful,
            gap_repairs_attempted,
        ),
        "gap_repair_new_evidence_count": gap_repair_new_evidence_count,
        "model_usage_trace_missing_count": model_usage_trace_missing_count,
        "model_usage_available_count": model_usage_available_count,
        "model_total_tokens": model_total_tokens,
        "cost_tracking_status": cost_tracking_status,
        "red_blue_audit_missing_count": red_blue_audit_missing_count,
        "red_blue_total_claims": red_blue_total_claims,
        "red_blue_unsupported_claims": red_blue_unsupported_claims,
        "unsupported_claim_rate": unsupported_claim_rate,
        "rag_metrics_present_count": rag_metrics_present_count,
        "rag_macro_metrics": rag_macro_metrics,
        "fulltext_required_count": fulltext_required_count,
        "fulltext_trace_incomplete_count": fulltext_trace_incomplete_count,
        "claim_bound_required_count": claim_bound_required_count,
        "claim_bound_artifact_missing_count": claim_bound_artifact_missing_count,
        "claim_verifier_required_count": claim_verifier_required_count,
        "claim_verifier_trace_incomplete_count": claim_verifier_trace_incomplete_count,
        "coverage_claim_gap_count": coverage_claim_gap_count,
        "coverage_claim_supported_count": coverage_claim_supported_count,
        "evidence_store_document_count": evidence_store_document_count,
        "evidence_store_chunk_count": evidence_store_chunk_count,
        "evidence_store_retrieval_event_count": evidence_store_retrieval_event_count,
        "evidence_store_chunk_score_count": evidence_store_chunk_score_count,
        "evidence_store_claim_count": evidence_store_claim_count,
        "evidence_store_claim_support_count": evidence_store_claim_support_count,
        "questions": question_rows,
        "official_summary": official_summary or {},
    }
    summary_path = reports_dir / "eval_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    first_config = (results[0].get("config") if results else {}) or {}
    ablation_row: dict[str, Any] = {
        "experiment_name": summary["experiment_name"],
        "question_count": summary["question_count"],
        "success_count": summary["success_count"],
        "run_success_rate": summary["run_success_rate"],
        "coverage_gap_count": coverage_gap_count,
        "retrieval_failure_count": retrieval_failure_count,
        "mock_provider_count": mock_provider_count,
        "fallback_used_count": fallback_used_count,
        "truncated_query_count": truncated_query_count,
        "source_constraint_violation_count": source_constraint_violation_count,
        "dag_supervisor_fallback_count": dag_supervisor_fallback_count,
        "duration_known_count": duration_known_count,
        "average_duration_seconds": average_duration_seconds,
        "max_duration_seconds": max_duration_seconds,
        "timed_out_count": timed_out_count,
        "latency_budget_overrun_count": latency_budget_overrun_count,
        "budget_issue_count": budget_issue_count,
        "budget_retry_count": budget_retry_count,
        "forced_synthesis_task_count": forced_synthesis_task_count,
        "active_search_success_rate": summary["active_search_success_rate"],
        "gap_repair_success_rate": summary["gap_repair_success_rate"],
        "gap_repair_new_evidence_count": gap_repair_new_evidence_count,
        "cost_tracking_status": summary["cost_tracking_status"],
        "model_usage_trace_missing_count": model_usage_trace_missing_count,
        "model_usage_available_count": model_usage_available_count,
        "model_total_tokens": model_total_tokens,
        "red_blue_audit_missing_count": red_blue_audit_missing_count,
        "red_blue_total_claims": red_blue_total_claims,
        "red_blue_unsupported_claims": red_blue_unsupported_claims,
        "unsupported_claim_rate": unsupported_claim_rate,
        "rag_metrics_present_count": rag_metrics_present_count,
        "fulltext_required_count": fulltext_required_count,
        "fulltext_trace_incomplete_count": fulltext_trace_incomplete_count,
        "claim_bound_required_count": claim_bound_required_count,
        "claim_bound_artifact_missing_count": claim_bound_artifact_missing_count,
        "claim_verifier_required_count": claim_verifier_required_count,
        "claim_verifier_trace_incomplete_count": claim_verifier_trace_incomplete_count,
        "coverage_claim_gap_count": coverage_claim_gap_count,
        "coverage_claim_supported_count": coverage_claim_supported_count,
        "evidence_store_document_count": evidence_store_document_count,
        "evidence_store_chunk_count": evidence_store_chunk_count,
        "evidence_store_retrieval_event_count": evidence_store_retrieval_event_count,
        "evidence_store_chunk_score_count": evidence_store_chunk_score_count,
        "evidence_store_claim_count": evidence_store_claim_count,
        "evidence_store_claim_support_count": evidence_store_claim_support_count,
        **{f"macro_{key}": value for key, value in rag_macro_metrics.items()},
        "red_blue_mode": first_config.get("red_blue_mode", "off"),
        "red_blue_enabled": first_config.get("red_blue_enabled", False),
        "retrieval_source_families": ",".join(
            first_config.get("retrieval_source_families") or []
        ),
    }
    if official_summary:
        ablation_row.update(
            _flatten_metrics("race", official_summary.get("race", {}).get("metrics", {}))
        )
        ablation_row.update(
            _flatten_metrics("fact", official_summary.get("fact", {}).get("metrics", {}))
        )
    ablation_path = reports_dir / "ablation_results.csv"
    _write_ablation_csv(ablation_path, ablation_row)

    runtime_health_path = reports_dir / "runtime_health_report.json"
    runtime_health_path.write_text(
        json.dumps(
            {
                "schema_version": "runtime_health_report_v1",
                "experiment_name": summary["experiment_name"],
                "duration": {
                    "known_question_count": duration_known_count,
                    "total_seconds": total_duration_seconds,
                    "average_seconds": average_duration_seconds,
                    "max_seconds": max_duration_seconds,
                    "timed_out_count": timed_out_count,
                    "budget_overrun_count": latency_budget_overrun_count,
                    "budget_unknown_count": latency_budget_unknown_count,
                },
                "budget": {
                    "total_dag_task_count": total_dag_task_count,
                    "successful_dag_task_count": successful_dag_task_count,
                    "task_budget_overrun_count": task_budget_overrun_count,
                    "retry_budget_overrun_count": retry_budget_overrun_count,
                    "issue_count": budget_issue_count,
                    "retry_count": budget_retry_count,
                    "forced_synthesis_task_count": forced_synthesis_task_count,
                },
                "active_search": {
                    "task_count": active_search_task_count,
                    "success_count": active_search_success_count,
                    "success_rate": summary["active_search_success_rate"],
                },
                "gap_repair": {
                    "attempted": gap_repairs_attempted,
                    "successful": gap_repairs_successful,
                    "success_rate": summary["gap_repair_success_rate"],
                    "new_evidence_count": gap_repair_new_evidence_count,
                },
                "cost": {
                    "status": summary["cost_tracking_status"],
                    "model_usage_trace_missing_count": model_usage_trace_missing_count,
                    "model_usage_available_count": model_usage_available_count,
                    "model_total_tokens": model_total_tokens,
                    "note": (
                        "Provider token usage is recorded when response metadata "
                        "includes it. Dollar cost is not estimated because provider "
                        "pricing changes outside this repository."
                    ),
                },
                "questions": [
                    {
                        "id": row["id"],
                        "duration_seconds": row["duration_seconds"],
                        "timed_out": row["timed_out"],
                        "latency_budget_status": row["latency_budget_status"],
                        "budget_total_tasks": row["budget_total_tasks"],
                        "budget_success_tasks": row["budget_success_tasks"],
                        "budget_retry_count": row["budget_retry_count"],
                        "budget_issue_count": row["budget_issue_count"],
                        "active_search_task_count": row["active_search_task_count"],
                        "active_search_success_count": row[
                            "active_search_success_count"
                        ],
                        "gap_repairs_attempted": row["gap_repairs_attempted"],
                        "gap_repairs_successful": row["gap_repairs_successful"],
                        "model_usage_trace_status": row["model_usage_trace_status"],
                        "model_usage_available": row["model_usage_available"],
                        "model_total_tokens": row["model_total_tokens"],
                        "cost_tracking_status": row["cost_tracking_status"],
                        "requires_fulltext_rag_trace": row[
                            "requires_fulltext_rag_trace"
                        ],
                        "fulltext_rag_trace_complete": row[
                            "fulltext_rag_trace_complete"
                        ],
                        "requires_claim_bound_artifacts": row[
                            "requires_claim_bound_artifacts"
                        ],
                        "claim_bound_artifacts_complete": row[
                            "claim_bound_artifacts_complete"
                        ],
                        "requires_claim_verifier_trace": row[
                            "requires_claim_verifier_trace"
                        ],
                        "claim_verifier_trace_complete": row[
                            "claim_verifier_trace_complete"
                        ],
                        "coverage_claim_gap_count": row[
                            "coverage_claim_gap_count"
                        ],
                        "coverage_claim_supported_count": row[
                            "coverage_claim_supported_count"
                        ],
                        "evidence_store_counts": row["evidence_store_counts"],
                    }
                    for row in question_rows
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    eval_summary_md = reports_dir / "eval_summary.md"
    _write_markdown(
        eval_summary_md,
        "Evaluation v2 Summary",
        [
            f"- Experiment: {summary['experiment_name']}",
            f"- Questions: {', '.join(summary['question_ids']) or '(none)'}",
            f"- Run success rate: {summary['run_success_rate']:.2%}",
            f"- Coverage high-priority gaps: {coverage_gap_count}",
            f"- Retrieval failed tasks: {retrieval_failure_count}",
            f"- Mock-provider retrieval tasks: {mock_provider_count}",
            f"- Provider fallback-used tasks: {fallback_used_count}",
            f"- Truncated provider queries: {truncated_query_count}",
            f"- Missing run manifests: {run_manifest_missing_count}",
            f"- Source constraint violations: {source_constraint_violation_count}",
            f"- DAG supervisor fallback count: {dag_supervisor_fallback_count}",
            f"- Timed-out questions: {timed_out_count}",
            f"- Latency budget overruns: {latency_budget_overrun_count}",
            f"- Active search success rate: {summary['active_search_success_rate']}",
            f"- Gap repair success rate: {summary['gap_repair_success_rate']}",
            f"- Cost tracking: {summary['cost_tracking_status']}",
            f"- Red-Blue audit missing count: {red_blue_audit_missing_count}",
            f"- Unsupported claim rate: {unsupported_claim_rate}",
            f"- RAG metrics present count: {rag_metrics_present_count}",
            f"- RAG macro metrics: {rag_macro_metrics or '(none)'}",
            f"- Fulltext trace incomplete count: {fulltext_trace_incomplete_count}",
            f"- Claim-bound artifact missing count: {claim_bound_artifact_missing_count}",
            f"- Claim verifier trace incomplete count: {claim_verifier_trace_incomplete_count}",
            f"- Coverage-claim alignment gaps: {coverage_claim_gap_count}",
            (
                "- Evidence store totals: "
                f"documents={evidence_store_document_count}, "
                f"chunks={evidence_store_chunk_count}, "
                f"retrieval_events={evidence_store_retrieval_event_count}, "
                f"chunk_scores={evidence_store_chunk_score_count}, "
                f"claims={evidence_store_claim_count}, "
                f"claim_supports={evidence_store_claim_support_count}"
            ),
            f"- Official modes: {', '.join(key for key in ['race', 'fact'] if key in (official_summary or {})) or '(not run)'}",
        ],
    )

    failed_rows = [row for row in question_rows if not row["success"] or row["error"]]
    _write_markdown(
        reports_dir / "badcase_analysis.md",
        "Badcase Analysis",
        [
            "\n".join(
                [
                    f"## {row['id']}",
                    f"- Success: {str(row['success']).lower()}",
                    f"- Error: {row['error'] or '(none)'}",
                    f"- Trace dir: {row['trace_dir']}",
                ]
            )
            for row in failed_rows
        ]
        or ["No failed agent runs recorded."],
    )
    _write_markdown(
        reports_dir / "coverage_failure_analysis.md",
        "Coverage Failure Analysis",
        [
            "\n".join(
                [
                    f"## {row['id']}",
                    f"- High-priority gaps: {', '.join(row['high_priority_gaps']) or '(none)'}",
                    f"- Status counts: {row['coverage_status_counts']}",
                    f"- Manifest: {row['run_manifest_status']}",
                ]
            )
            for row in question_rows
            if row["high_priority_gaps"] or row["run_manifest_status"] == "missing"
        ]
        or ["No coverage failures recorded."],
    )
    _write_markdown(
        reports_dir / "retrieval_failure_analysis.md",
        "Retrieval Failure Analysis",
        [
            "\n".join(
                [
                    f"## {row['id']}",
                    f"- Failed retrieval tasks: {', '.join(row['failed_retrieval_tasks']) or '(none)'}",
                    f"- Mock-provider tasks: {', '.join(row['mock_provider_tasks']) or '(none)'}",
                    f"- Fallback-used tasks: {', '.join(row['fallback_used_tasks']) or '(none)'}",
                    f"- Truncated-query tasks: {', '.join(row['truncated_query_tasks']) or '(none)'}",
                    f"- Source constraint: {row['source_constraint']}",
                    f"- Source-constraint violations: {len(row['source_constraint_violation_urls'])}",
                    f"- Provider errors: {row['provider_error_count']}",
                    f"- Fallbacks: {row['fallback_count']}",
                    *[
                        f"  - {url}"
                        for url in row["source_constraint_violation_urls"]
                    ],
                ]
            )
            for row in question_rows
            if (
                row["failed_retrieval_tasks"]
                or row["mock_provider_tasks"]
                or row["fallback_used_tasks"]
                or row["truncated_query_tasks"]
                or row["source_constraint_violation_urls"]
                or row["provider_error_count"]
            )
        ]
        or ["No retrieval failures recorded."],
    )
    return {
        "eval_summary_json": summary_path,
        "eval_summary_md": eval_summary_md,
        "ablation_results_csv": ablation_path,
        "runtime_health_report_json": runtime_health_path,
        "badcase_analysis_md": reports_dir / "badcase_analysis.md",
        "coverage_failure_analysis_md": reports_dir / "coverage_failure_analysis.md",
        "retrieval_failure_analysis_md": reports_dir / "retrieval_failure_analysis.md",
    }


def _metric_value(summary: dict[str, Any], aliases: list[str]) -> float | None:
    official_summary = summary.get("official_summary") or {}
    flattened: dict[str, Any] = {}
    for key, value in summary.items():
        if isinstance(value, int | float | str):
            flattened[str(key).lower()] = value
    for group_name, group in official_summary.items():
        if isinstance(group, dict):
            metrics = group.get("metrics") or {}
            if isinstance(metrics, dict):
                for key, value in metrics.items():
                    flattened[f"{group_name}_{key}".lower()] = value
                    flattened[str(key).lower()] = value
    for alias in aliases:
        value = flattened.get(alias.lower())
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def build_metric_acceptance_report(
    *,
    baseline_summary: dict[str, Any],
    candidate_summary: dict[str, Any],
    min_success_rate_delta: float = -0.05,
    max_fact_valid_rate_delta: float = -0.02,
    max_unsupported_claim_rate_delta: float = 0.02,
) -> dict[str, Any]:
    """Compare baseline and AgentX v2 eval summaries against the metric gate."""

    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    expected_ids = set(candidate_summary.get("required_question_ids") or [])
    candidate_ids = set(candidate_summary.get("question_ids") or [])
    baseline_ids = set(baseline_summary.get("question_ids") or [])
    add_check(
        "all_fixed_questions_present",
        bool(candidate_summary.get("all_fixed_questions_present"))
        and bool(baseline_summary.get("all_fixed_questions_present")),
        (
            f"baseline={sorted(baseline_ids)}, candidate={sorted(candidate_ids)}, "
            f"required={sorted(expected_ids)}"
        ),
    )
    add_check(
        "no_mock_provider_contamination",
        int(candidate_summary.get("mock_provider_count") or 0) == 0
        and int(baseline_summary.get("mock_provider_count") or 0) == 0,
        (
            f"baseline mock_provider_count={baseline_summary.get('mock_provider_count')}, "
            f"candidate mock_provider_count={candidate_summary.get('mock_provider_count')}"
        ),
    )
    add_check(
        "all_run_manifests_present",
        baseline_summary.get("run_manifest_missing_count") == 0
        and candidate_summary.get("run_manifest_missing_count") == 0,
        (
            "baseline run_manifest_missing_count="
            f"{baseline_summary.get('run_manifest_missing_count')}, "
            "candidate run_manifest_missing_count="
            f"{candidate_summary.get('run_manifest_missing_count')}"
        ),
    )
    add_check(
        "no_source_constraint_violations",
        int(candidate_summary.get("source_constraint_violation_count") or 0) == 0,
        (
            "baseline source_constraint_violation_count="
            f"{baseline_summary.get('source_constraint_violation_count')}, "
            "candidate source_constraint_violation_count="
            f"{candidate_summary.get('source_constraint_violation_count')}"
        ),
    )
    add_check(
        "no_timed_out_questions",
        int(candidate_summary.get("timed_out_count") or 0) == 0
        and int(baseline_summary.get("timed_out_count") or 0) == 0,
        (
            f"baseline timed_out_count={baseline_summary.get('timed_out_count')}, "
            f"candidate timed_out_count={candidate_summary.get('timed_out_count')}"
        ),
    )
    add_check(
        "no_latency_budget_overruns",
        int(candidate_summary.get("latency_budget_overrun_count") or 0) == 0
        and int(baseline_summary.get("latency_budget_overrun_count") or 0) == 0,
        (
            "baseline latency_budget_overrun_count="
            f"{baseline_summary.get('latency_budget_overrun_count')}, "
            "candidate latency_budget_overrun_count="
            f"{candidate_summary.get('latency_budget_overrun_count')}"
        ),
    )
    add_check(
        "no_task_budget_overruns",
        int(candidate_summary.get("task_budget_overrun_count") or 0) == 0
        and int(baseline_summary.get("task_budget_overrun_count") or 0) == 0
        and int(candidate_summary.get("retry_budget_overrun_count") or 0) == 0
        and int(baseline_summary.get("retry_budget_overrun_count") or 0) == 0,
        (
            "baseline task/retry overruns="
            f"{baseline_summary.get('task_budget_overrun_count')}/"
            f"{baseline_summary.get('retry_budget_overrun_count')}, "
            "candidate task/retry overruns="
            f"{candidate_summary.get('task_budget_overrun_count')}/"
            f"{candidate_summary.get('retry_budget_overrun_count')}"
        ),
    )
    baseline_success = float(baseline_summary.get("run_success_rate") or 0.0)
    candidate_success = float(candidate_summary.get("run_success_rate") or 0.0)
    add_check(
        "run_success_rate_stable",
        candidate_success >= baseline_success + min_success_rate_delta,
        f"baseline={baseline_success:.4f}, candidate={candidate_success:.4f}",
    )

    metric_specs = [
        (
            "race_overall_improves",
            ["race_overall", "overall", "overall_score", "overall score"],
            0.0,
            "higher",
        ),
        (
            "race_comprehensiveness_improves",
            ["race_comprehensiveness", "comprehensiveness"],
            0.0,
            "higher",
        ),
        (
            "race_instruction_following_improves",
            [
                "race_instruction_following",
                "instruction_following",
                "instruction following",
            ],
            0.0,
            "higher",
        ),
        (
            "fact_valid_rate_non_regression",
            ["fact_valid_rate", "valid_rate", "valid rate"],
            max_fact_valid_rate_delta,
            "higher",
        ),
        (
            "unsupported_claim_rate_non_regression",
            [
                "unsupported_claim_rate",
                "red_blue_unsupported_claim_rate",
                "unsupported claim rate",
            ],
            max_unsupported_claim_rate_delta,
            "lower",
        ),
    ]
    for name, aliases, threshold, direction in metric_specs:
        baseline_value = _metric_value(baseline_summary, aliases)
        candidate_value = _metric_value(candidate_summary, aliases)
        if baseline_value is None or candidate_value is None:
            add_check(
                name,
                False,
                (
                    "missing metric "
                    f"baseline={baseline_value}, candidate={candidate_value}, aliases={aliases}"
                ),
            )
            continue
        delta = candidate_value - baseline_value
        passed = delta >= threshold if direction == "higher" else delta <= threshold
        add_check(
            name,
            passed,
            (
                f"baseline={baseline_value:.4f}, candidate={candidate_value:.4f}, "
                f"delta={delta:.4f}, threshold={threshold:.4f}"
            ),
        )

    return {
        "schema_version": "agentx_v2_metric_acceptance_v1",
        "status": "passed" if all(check["passed"] for check in checks) else "failed",
        "checks": checks,
    }


def write_metric_acceptance_report(
    *,
    baseline_summary_path: Path,
    candidate_summary_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    baseline_summary = json.loads(baseline_summary_path.read_text(encoding="utf-8"))
    candidate_summary = json.loads(candidate_summary_path.read_text(encoding="utf-8"))
    report = build_metric_acceptance_report(
        baseline_summary=baseline_summary,
        candidate_summary=candidate_summary,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def build_agent_output_gate(
    summary: dict[str, Any],
    *,
    require_source_constraints: bool = True,
) -> dict[str, Any]:
    """Check whether agent outputs are clean enough for official scoring."""

    checks = [
        {
            "name": "all_fixed_questions_present",
            "passed": bool(summary.get("all_fixed_questions_present")),
            "detail": f"question_ids={summary.get('question_ids')}",
        },
        {
            "name": "all_questions_succeeded",
            "passed": float(summary.get("run_success_rate") or 0.0) == 1.0,
            "detail": f"run_success_rate={summary.get('run_success_rate')}",
        },
        {
            "name": "no_mock_provider_contamination",
            "passed": int(summary.get("mock_provider_count") or 0) == 0,
            "detail": f"mock_provider_count={summary.get('mock_provider_count')}",
        },
        {
            "name": "all_run_manifests_present",
            "passed": summary.get("run_manifest_missing_count") == 0,
            "detail": (
                f"run_manifest_missing_count="
                f"{summary.get('run_manifest_missing_count')}"
            ),
        },
        {
            "name": "no_dag_supervisor_fallbacks",
            "passed": int(summary.get("dag_supervisor_fallback_count") or 0) == 0,
            "detail": (
                "dag_supervisor_fallback_count="
                f"{summary.get('dag_supervisor_fallback_count')}"
            ),
        },
        {
            "name": "fulltext_rag_trace_complete_when_required",
            "passed": int(summary.get("fulltext_trace_incomplete_count") or 0) == 0,
            "detail": (
                "fulltext_required_count="
                f"{summary.get('fulltext_required_count')}, "
                "fulltext_trace_incomplete_count="
                f"{summary.get('fulltext_trace_incomplete_count')}, "
                "evidence_store_document_count="
                f"{summary.get('evidence_store_document_count')}, "
                "evidence_store_chunk_count="
                f"{summary.get('evidence_store_chunk_count')}, "
                "evidence_store_retrieval_event_count="
                f"{summary.get('evidence_store_retrieval_event_count')}"
            ),
        },
        {
            "name": "claim_bound_artifacts_complete_when_required",
            "passed": int(summary.get("claim_bound_artifact_missing_count") or 0)
            == 0,
            "detail": (
                "claim_bound_required_count="
                f"{summary.get('claim_bound_required_count')}, "
                "claim_bound_artifact_missing_count="
                f"{summary.get('claim_bound_artifact_missing_count')}"
            ),
        },
        {
            "name": "claim_verifier_trace_complete_when_required",
            "passed": int(summary.get("claim_verifier_trace_incomplete_count") or 0)
            == 0,
            "detail": (
                "claim_verifier_required_count="
                f"{summary.get('claim_verifier_required_count')}, "
                "claim_verifier_trace_incomplete_count="
                f"{summary.get('claim_verifier_trace_incomplete_count')}, "
                "evidence_store_claim_count="
                f"{summary.get('evidence_store_claim_count')}, "
                "evidence_store_claim_support_count="
                f"{summary.get('evidence_store_claim_support_count')}, "
                "coverage_claim_gap_count="
                f"{summary.get('coverage_claim_gap_count')}"
            ),
        },
        {
            "name": "no_timed_out_questions",
            "passed": int(summary.get("timed_out_count") or 0) == 0,
            "detail": f"timed_out_count={summary.get('timed_out_count')}",
        },
        {
            "name": "no_latency_budget_overruns",
            "passed": int(summary.get("latency_budget_overrun_count") or 0) == 0,
            "detail": (
                "latency_budget_overrun_count="
                f"{summary.get('latency_budget_overrun_count')}"
            ),
        },
        {
            "name": "no_task_budget_overruns",
            "passed": int(summary.get("task_budget_overrun_count") or 0) == 0
            and int(summary.get("retry_budget_overrun_count") or 0) == 0,
            "detail": (
                f"task_budget_overrun_count={summary.get('task_budget_overrun_count')}, "
                f"retry_budget_overrun_count={summary.get('retry_budget_overrun_count')}"
            ),
        },
    ]
    if require_source_constraints:
        checks.append(
            {
                "name": "no_source_constraint_violations",
                "passed": int(summary.get("source_constraint_violation_count") or 0)
                == 0,
                "detail": (
                    "source_constraint_violation_count="
                    f"{summary.get('source_constraint_violation_count')}"
                ),
            }
        )
    return {
        "schema_version": "agent_output_gate_v1",
        "source_constraints_required": require_source_constraints,
        "status": "passed" if all(check["passed"] for check in checks) else "failed",
        "checks": checks,
    }


def _write_official_eval_summary(
    paths: dict[str, Path],
    summary: dict[str, Any],
) -> dict[str, Any]:
    reports_dir = paths["reports_dir"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    summary["summary_path"] = str(summary_path)
    summary["eval_v2"] = {
        key: str(value)
        for key, value in write_eval_v2_artifacts(
            paths,
            official_summary=summary,
        ).items()
    }
    return summary


def _build_eval_env(vendor_root: Path) -> dict[str, str]:
    env = os.environ.copy()
    if "LLM_BACKEND" not in env:
        if env.get("DEEPSEEK_API_KEY"):
            env["LLM_BACKEND"] = "deepseek"
        elif env.get("OPENAI_API_KEY"):
            env["LLM_BACKEND"] = "openai"
        elif env.get("OPENROUTER_API_KEY"):
            env["LLM_BACKEND"] = "openrouter"
    if env.get("LLM_BACKEND", "").lower() == "deepseek":
        env.setdefault("RACE_MODEL", "deepseek-v4-flash")
        env.setdefault("FACT_MODEL", "deepseek-v4-flash")
        # Strip LangChain provider prefix if present in inherited env vars
        for key in ("RACE_MODEL", "FACT_MODEL"):
            val = env.get(key, "")
            if val.startswith("deepseek:"):
                env[key] = val.split(":", 1)[1]
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(vendor_root) if not existing_pythonpath else f"{vendor_root}:{existing_pythonpath}"
    return env


def run_official_evaluation(
    base_dir: Path,
    experiment_name: str,
    model_name: str,
    *,
    mode: str = "all",
    max_workers: int = 5,
    force: bool = True,
) -> dict[str, Any]:
    load_dotenv(REPO_ROOT / ".env")
    if mode not in {"race", "fact", "all"}:
        raise ValueError(f"Unsupported mode: {mode}")

    paths = build_official_subset(base_dir, experiment_name)
    vendor_root = ensure_official_vendor(base_dir)
    raw_paths = export_raw_data(base_dir, experiment_name, model_name)
    workspace = paths["official_workspace"]
    workspace_abs = workspace.resolve()
    vendor_root_abs = vendor_root.resolve()
    env = _build_eval_env(vendor_root_abs)

    backend = env.get("LLM_BACKEND", "").lower()
    if backend == "deepseek":
        if not env.get("DEEPSEEK_API_KEY"):
            raise RuntimeError("Official DRB evaluation with LLM_BACKEND=deepseek requires DEEPSEEK_API_KEY.")
    elif backend == "openrouter":
        if not env.get("OPENROUTER_API_KEY"):
            raise RuntimeError("Official DRB evaluation with LLM_BACKEND=openrouter requires OPENROUTER_API_KEY.")
    else:
        if not env.get("OPENAI_API_KEY") and not env.get("OPENROUTER_API_KEY"):
            raise RuntimeError("Official DRB evaluation requires OPENAI_API_KEY, OPENROUTER_API_KEY, or DEEPSEEK_API_KEY.")
    if mode in {"fact", "all"} and not env.get("JINA_API_KEY"):
        raise RuntimeError("FACT evaluation requires JINA_API_KEY.")

    summary: dict[str, Any] = {
        "experiment_name": sanitize_name(experiment_name),
        "model_name": model_name,
        "mode": mode,
        "raw_data_path": str(raw_paths["raw_output_path"]),
        "workspace": str(workspace),
        "question_count": len(load_jsonl(paths["subset_dir"] / "query.jsonl")),
    }

    if mode in {"race", "all"}:
        race_output_dir = workspace_abs / "results" / "race" / model_name
        race_output_dir.mkdir(parents=True, exist_ok=True)
        race_cmd = [
            sys.executable,
            str(vendor_root_abs / "deepresearch_bench_race.py"),
            model_name,
            "--raw_data_dir",
            str(workspace_abs / "data" / "test_data" / "raw_data"),
            "--max_workers",
            str(max_workers),
            "--query_file",
            str(workspace_abs / "data" / "prompt_data" / "query.jsonl"),
            "--output_dir",
            str(race_output_dir),
        ]
        if force:
            race_cmd.append("--force")
        run_command(race_cmd, cwd=workspace, env=env)
        summary["race"] = {
            "result_file": str(race_output_dir / "race_result.txt"),
            "raw_results_file": str(race_output_dir / "raw_results.jsonl"),
            "metrics": parse_metrics_file(race_output_dir / "race_result.txt"),
        }
        _write_official_eval_summary(paths, summary)

    if mode in {"fact", "all"}:
        fact_output_dir = workspace_abs / "results" / "fact" / model_name
        fact_output_dir.mkdir(parents=True, exist_ok=True)
        raw_data_path = workspace_abs / "data" / "test_data" / "raw_data" / f"{model_name}.jsonl"
        query_path = workspace_abs / "data" / "prompt_data" / "query.jsonl"
        fact_steps = [
            [
                sys.executable,
                "-m",
                "utils.extract",
                "--raw_data_path",
                str(raw_data_path),
                "--output_path",
                str(fact_output_dir / "extracted.jsonl"),
                "--query_data_path",
                str(query_path),
                "--n_total_process",
                str(max_workers),
            ],
            [
                sys.executable,
                "-m",
                "utils.deduplicate",
                "--raw_data_path",
                str(fact_output_dir / "extracted.jsonl"),
                "--output_path",
                str(fact_output_dir / "deduplicated.jsonl"),
                "--query_data_path",
                str(query_path),
                "--n_total_process",
                str(max_workers),
            ],
            [
                sys.executable,
                "-m",
                "utils.scrape",
                "--raw_data_path",
                str(fact_output_dir / "deduplicated.jsonl"),
                "--output_path",
                str(fact_output_dir / "scraped.jsonl"),
                "--n_total_process",
                str(max_workers),
            ],
            [
                sys.executable,
                "-m",
                "utils.validate",
                "--raw_data_path",
                str(fact_output_dir / "scraped.jsonl"),
                "--output_path",
                str(fact_output_dir / "validated.jsonl"),
                "--query_data_path",
                str(query_path),
                "--n_total_process",
                str(max_workers),
            ],
            [
                sys.executable,
                "-m",
                "utils.stat",
                "--input_path",
                str(fact_output_dir / "validated.jsonl"),
                "--output_path",
                str(fact_output_dir / "fact_result.txt"),
            ],
        ]
        for command in fact_steps:
            try:
                run_command(command, cwd=workspace, env=env)
            except subprocess.CalledProcessError as exc:
                summary["fact"] = {
                    "status": "failed",
                    "failed_command": command,
                    "returncode": exc.returncode,
                    "error": str(exc),
                    "metrics": {},
                }
                _write_official_eval_summary(paths, summary)
                raise

        summary["fact"] = {
            "status": "passed",
            "result_file": str(fact_output_dir / "fact_result.txt"),
            "validated_file": str(fact_output_dir / "validated.jsonl"),
            "metrics": parse_metrics_file(fact_output_dir / "fact_result.txt"),
        }

    return _write_official_eval_summary(paths, summary)


def run_full_mini_eval(
    base_dir: Path,
    experiment_name: str,
    model_name: str,
    *,
    config_file: Path | None = None,
    mode: str = "all",
    max_workers: int = 5,
    force: bool = True,
    agent_timeout_seconds: int | None = None,
    resume_agent: bool = False,
) -> dict[str, Any]:
    build_official_subset(base_dir, experiment_name)
    run_agent_for_subset(
        base_dir,
        experiment_name,
        config_file,
        agent_timeout_seconds=agent_timeout_seconds,
        resume_agent=resume_agent,
    )
    export_raw_data(base_dir, experiment_name, model_name)
    return run_official_evaluation(
        base_dir,
        experiment_name,
        model_name,
        mode=mode,
        max_workers=max_workers,
        force=force,
    )
