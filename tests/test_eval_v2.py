import csv
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from tests.drb_mini_eval.ablation import build_ablation_config
from tests.drb_mini_eval.common import (
    _agent_success_blocker,
    _build_eval_env,
    _can_resume_agent_row,
    _filter_tasks_by_question_ids,
    _load_resumable_success_rows,
    _redact_secret_like_strings,
    _redact_sensitive_config,
    _resolve_question_evidence_store_path,
    _resolve_question_trace_dir,
    _write_agent_run_outputs,
    build_agent_output_gate,
    build_metric_acceptance_report,
    get_experiment_paths,
    write_eval_v2_artifacts,
    write_jsonl,
    write_metric_acceptance_report,
)
from tests.drb_mini_eval.run_metric_gate_pair import _write_failed_gate_with_errors


def test_eval_v2_artifacts_summarize_traces(tmp_path):
    paths = get_experiment_paths(tmp_path, "eval-v2-smoke")
    trace_dir = paths["runs_dir"] / "traces" / "drb_008"
    trace_dir.mkdir(parents=True, exist_ok=True)
    (trace_dir / "coverage_trace.json").write_text(
        json.dumps(
            {
                "high_priority_gaps": ["COV_002"],
                "items": [
                    {"coverage_id": "COV_001", "status": "covered"},
                    {"coverage_id": "COV_002", "status": "weak"},
                ],
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "retrieval_trace.json").write_text(
        json.dumps(
            [
                    {
                        "task_id": "T1",
                        "retrieval_status": "success",
                        "provider": "tavily",
                        "source_count": 2,
                        "query_was_truncated": True,
                    },
                {
                    "task_id": "T2",
                    "retrieval_status": "failed",
                    "provider": "local_mock",
                    "fallback_used": True,
                },
                {
                    "task_id": "T_SYN",
                    "retrieval_status": "failed",
                    "provider": "internal_synthesis",
                },
            ]
        ),
        encoding="utf-8",
    )
    (trace_dir / "provider_error_trace.json").write_text(
        json.dumps([{"task_id": "T2", "error_type": "retrieval_failed"}]),
        encoding="utf-8",
    )
    (trace_dir / "fallback_trace.json").write_text(
        json.dumps([{"task_id": "T2", "from_source_family": "memory"}]),
        encoding="utf-8",
    )
    (trace_dir / "run_manifest.json").write_text("{}", encoding="utf-8")
    (trace_dir / "dag_issues.json").write_text(
        json.dumps([{"type": "dag_supervisor_fallback"}]),
        encoding="utf-8",
    )
    (trace_dir / "budget_trace.json").write_text(
        json.dumps(
            {
                "budget_policy": {
                    "max_dag_tasks": 3,
                    "max_task_retries": 1,
                    "dag_global_timeout": 10,
                },
                "observed_usage": {
                    "total_tasks": 2,
                    "success_tasks": 1,
                    "retry_count": 1,
                    "max_retry_count": 1,
                    "issue_count": 1,
                    "forced_synthesis_tasks": 0,
                },
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "gap_repair_summary.json").write_text(
        json.dumps(
            {
                "attempted_repairs": 2,
                "successful_repairs": 1,
                "new_evidence_count": 3,
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "model_usage_trace.json").write_text(
        json.dumps(
            {
                "schema_version": "model_usage_trace_v1",
                "totals": {
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                    "usage_available": True,
                },
                "cost": {"status": "token_usage_recorded_no_price"},
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(
            {
                "summary": {
                    "total_claims": 4,
                    "unsupported_claims": 1,
                    "unsupported_claim_rate": 0.25,
                }
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps(
            {
                "claim_support_rate": 0.75,
                "unsupported_claim_rate": 0.25,
                "citation_validity_rate": 0.8,
                "source_compliance_rate": 0.9,
                "task_evidence_precision": 0.6,
                "retrieval_event_count": 3,
                "embedding_call_count": 1,
                "llm_call_count": 4,
            }
        ),
        encoding="utf-8",
    )
    write_jsonl(
        paths["runs_dir"] / "results.jsonl",
        [
            {
                "id": "drb_008",
                "official_id": 8,
                "success": True,
                "error": None,
                "duration_seconds": 12.0,
                "timed_out": False,
                "trace_dir": str(trace_dir),
                "config": {
                    "red_blue_enabled": False,
                    "red_blue_mode": "off",
                    "retrieval_source_families": ["web", "memory"],
                    "final_report_timeout_seconds": 5,
                },
            },
            {
                "id": "drb_069",
                "official_id": 69,
                "success": False,
                "error": "model timeout",
                "timed_out": True,
                "trace_dir": str(paths["runs_dir"] / "traces" / "drb_069"),
                "config": {},
            },
        ],
    )

    artifacts = write_eval_v2_artifacts(
        paths,
        official_summary={"race": {"metrics": {"overall": 0.75}}},
    )
    summary = json.loads(artifacts["eval_summary_json"].read_text(encoding="utf-8"))
    with artifacts["ablation_results_csv"].open("r", encoding="utf-8") as handle:
        csv_row = next(csv.DictReader(handle))

    assert summary["schema_version"] == "eval_v2_summary_v1"
    assert summary["all_fixed_questions_present"] is False
    assert summary["coverage_gap_count"] == 1
    assert summary["retrieval_failure_count"] == 1
    assert summary["mock_provider_count"] == 1
    assert summary["fallback_used_count"] == 1
    assert summary["truncated_query_count"] == 1
    assert summary["run_manifest_missing_count"] == 1
    assert summary["dag_supervisor_fallback_count"] == 1
    assert summary["duration_known_count"] == 1
    assert summary["max_duration_seconds"] == 12.0
    assert summary["timed_out_count"] == 1
    assert summary["latency_budget_overrun_count"] == 0
    assert summary["budget_issue_count"] == 1
    assert summary["budget_retry_count"] == 1
    assert summary["active_search_task_count"] == 1
    assert summary["active_search_success_rate"] == 1.0
    assert summary["gap_repairs_attempted"] == 2
    assert summary["gap_repair_success_rate"] == 0.5
    assert summary["gap_repair_new_evidence_count"] == 3
    assert summary["model_usage_trace_missing_count"] == 1
    assert summary["model_usage_available_count"] == 1
    assert summary["model_total_tokens"] == 15
    assert summary["cost_tracking_status"] == "token_usage_recorded_no_price"
    assert summary["red_blue_audit_missing_count"] == 1
    assert summary["red_blue_total_claims"] == 4
    assert summary["red_blue_unsupported_claims"] == 1
    assert summary["unsupported_claim_rate"] == 0.25
    assert summary["rag_metrics_present_count"] == 1
    assert summary["rag_macro_metrics"]["rag_claim_support_rate"] == 0.75
    assert summary["rag_macro_metrics"]["rag_source_compliance_rate"] == 0.9
    assert csv_row["retrieval_source_families"] == "web,memory"
    assert csv_row["mock_provider_count"] == "1"
    assert csv_row["gap_repair_success_rate"] == "0.5"
    assert csv_row["unsupported_claim_rate"] == "0.25"
    assert csv_row["rag_metrics_present_count"] == "1"
    assert csv_row["dag_supervisor_fallback_count"] == "1"
    assert csv_row["macro_rag_claim_support_rate"] == "0.75"
    assert csv_row["macro_rag_source_compliance_rate"] == "0.9"
    assert csv_row["race_overall"] == "0.75"
    runtime_health = json.loads(
        artifacts["runtime_health_report_json"].read_text(encoding="utf-8")
    )
    assert runtime_health["schema_version"] == "runtime_health_report_v1"
    assert runtime_health["duration"]["budget_overrun_count"] == 0
    assert runtime_health["active_search"]["success_rate"] == 1.0
    assert runtime_health["gap_repair"]["new_evidence_count"] == 3
    assert runtime_health["cost"]["status"] == "token_usage_recorded_no_price"
    assert runtime_health["cost"]["model_total_tokens"] == 15
    assert "model timeout" in artifacts["badcase_analysis_md"].read_text(
        encoding="utf-8"
    )
    assert "COV_002" in artifacts["coverage_failure_analysis_md"].read_text(
        encoding="utf-8"
    )
    assert "Provider errors: 1" in artifacts["retrieval_failure_analysis_md"].read_text(
        encoding="utf-8"
    )
    assert "Mock-provider tasks: T2" in artifacts[
        "retrieval_failure_analysis_md"
    ].read_text(encoding="utf-8")
    assert "Truncated-query tasks: T1" in artifacts[
        "retrieval_failure_analysis_md"
    ].read_text(encoding="utf-8")
    assert "DAG supervisor fallback count: 1" in artifacts[
        "eval_summary_md"
    ].read_text(encoding="utf-8")


def test_agent_success_blocker_rejects_dag_supervisor_fallback(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_issues.json").write_text(
        json.dumps(
            [
                {
                    "type": "dag_supervisor_fallback",
                    "message": "Could not parse response content as the length limit was reached",
                }
            ]
        ),
        encoding="utf-8",
    )

    blocker = _agent_success_blocker(
        final_report="# Report\n\nLooks complete but has no DAG evidence.",
        trace_dir=trace_dir,
        config_snapshot={"enable_dag_research_planning": True},
    )

    assert blocker == "dag_supervisor_fallback_before_research"


def test_agent_success_blocker_requires_dag_plan_for_dag_runs(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()

    blocker = _agent_success_blocker(
        final_report="# Report\n\nLooks complete but has no DAG plan.",
        trace_dir=trace_dir,
        config_snapshot={"enable_dag_research_planning": True},
    )

    assert blocker == "dag_plan_missing_for_dag_enabled_run"


def _write_minimal_evidence_store(
    path: Path,
    *,
    documents: int = 0,
    chunks: int = 0,
    retrieval_events: int = 0,
    chunk_scores: int = 0,
    claims: int = 0,
    claim_supports: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE evidence_chunks (id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE retrieval_events (id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE chunk_scores (id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE claims (id INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE claim_support (id INTEGER PRIMARY KEY)")
        for _ in range(documents):
            connection.execute("INSERT INTO documents DEFAULT VALUES")
        for _ in range(chunks):
            connection.execute("INSERT INTO evidence_chunks DEFAULT VALUES")
        for _ in range(retrieval_events):
            connection.execute("INSERT INTO retrieval_events DEFAULT VALUES")
        for _ in range(chunk_scores):
            connection.execute("INSERT INTO chunk_scores DEFAULT VALUES")
        for _ in range(claims):
            connection.execute("INSERT INTO claims DEFAULT VALUES")
        for _ in range(claim_supports):
            connection.execute("INSERT INTO claim_support DEFAULT VALUES")


def test_agent_success_blocker_requires_fulltext_rag_trace_when_configured(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "fulltext_evidence_store_missing_for_fulltext_run"


def test_agent_success_blocker_requires_claim_bound_artifacts(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")
    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
    )
    (trace_dir / "coverage_evidence_pack.json").write_text("[]", encoding="utf-8")

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "claim_evidence_outline.json_missing_for_claim_bound_run"


def test_agent_success_blocker_rejects_empty_claim_bound_artifacts(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")
    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
    )
    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps([{"coverage_id": "COV_001", "top_evidence": []}]),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_outline.json").write_text(
        json.dumps({"items": []}),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps({"valid_marker_count": 0}),
        encoding="utf-8",
    )

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "coverage_evidence_pack_empty_for_claim_bound_run"

    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps(
            [
                {
                    "coverage_id": "COV_001",
                    "top_evidence": [{"evidence_id": "E1"}],
                }
            ]
        ),
        encoding="utf-8",
    )

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "claim_evidence_outline_empty_for_claim_bound_run"


def test_agent_success_blocker_requires_claim_verifier_trace_when_configured(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")
    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
        claims=1,
        claim_supports=0,
    )
    for artifact_name in (
        "coverage_evidence_pack.json",
        "claim_evidence_outline.json",
        "citation_render_trace.json",
        "claims.json",
        "claim_evidence_bindings.json",
        "red_blue_audit.json",
        "coverage_claim_alignment_trace.json",
    ):
        payload = [{"evidence_id": "CHUNK_1"}]
        if artifact_name == "coverage_evidence_pack.json":
            payload = [{"top_evidence": [{"evidence_id": "CHUNK_1"}]}]
        elif artifact_name == "claim_evidence_outline.json":
            payload = {"items": [{"claim": "supported"}]}
        elif artifact_name == "coverage_claim_alignment_trace.json":
            payload = {"coverage_claim_gap_count": 0}
        (trace_dir / artifact_name).write_text(json.dumps(payload), encoding="utf-8")

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "enable_claim_level_verifier": True,
            "red_blue_enabled": True,
            "red_blue_mode": "lite",
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "claim_support_records_missing_for_claim_verifier_run"

    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
        claims=1,
        claim_supports=1,
    )

    assert (
        _agent_success_blocker(
            final_report="# Report",
            trace_dir=trace_dir,
            config_snapshot={
                "enable_dag_research_planning": True,
                "rag_profile": "dag_fulltext_claim_bound",
                "enable_fulltext_ingestion": True,
                "enable_claim_bound_writer": True,
                "enable_claim_level_verifier": True,
                "red_blue_enabled": True,
                "red_blue_mode": "lite",
                "evidence_store_path": str(trace_dir / "evidence.db"),
            },
        )
        is None
    )


def test_run_rag_ablation_report_cli_accepts_eval_summaries(tmp_path):
    baseline = tmp_path / "baseline_eval_summary.json"
    candidate = tmp_path / "candidate_eval_summary.json"
    output_json = tmp_path / "rag_ablation.json"
    baseline.write_text(
        json.dumps(
            {
                "experiment_name": "baseline",
                "rag_macro_metrics": {
                    "rag_claim_support_rate": 0.5,
                    "rag_source_compliance_rate": 0.9,
                },
            }
        ),
        encoding="utf-8",
    )
    candidate.write_text(
        json.dumps(
            {
                "experiment_name": "agentx",
                "rag_macro_metrics": {
                    "rag_claim_support_rate": 0.8,
                    "rag_source_compliance_rate": 0.7,
                },
            }
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "tests/drb_mini_eval/run_rag_ablation_report.py",
            "--baseline",
            str(baseline),
            "--candidate",
            str(candidate),
            "--baseline-name",
            "baseline",
            "--candidate-name",
            "agentx",
            "--output-json",
            str(output_json),
        ],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    payload = json.loads(output_json.read_text(encoding="utf-8"))
    markdown = output_json.with_suffix(".md").read_text(encoding="utf-8")
    stdout = json.loads(result.stdout)

    assert payload["baseline_run_id"] == "baseline"
    assert payload["candidate_run_id"] == "agentx"
    assert any(
        item["metric"] == "source_compliance_rate"
        for item in payload["regressions"]
    )
    assert "# RAG Ablation: baseline -> agentx" in markdown
    assert stdout["output_json"] == str(output_json)


def test_eval_v2_artifacts_track_fulltext_and_claim_bound_trace_health(tmp_path):
    paths = get_experiment_paths(tmp_path, "fulltext-health")
    trace_dir = paths["runs_dir"] / "traces" / "drb_069"
    trace_dir.mkdir(parents=True, exist_ok=True)
    evidence_db = trace_dir / "evidence.db"
    _write_minimal_evidence_store(
        evidence_db,
        documents=2,
        chunks=3,
        retrieval_events=1,
        chunk_scores=4,
    )
    (trace_dir / "run_manifest.json").write_text("{}", encoding="utf-8")
    (trace_dir / "rag_metrics.json").write_text(
        json.dumps({"retrieval_event_count": 1}),
        encoding="utf-8",
    )
    (trace_dir / "coverage_evidence_pack.json").write_text("[]", encoding="utf-8")
    (trace_dir / "claim_evidence_outline.json").write_text("{}", encoding="utf-8")
    (trace_dir / "citation_render_trace.json").write_text("{}", encoding="utf-8")
    write_jsonl(
        paths["runs_dir"] / "results.jsonl",
        [
            {
                "id": "drb_069",
                "official_id": 69,
                "success": True,
                "error": None,
                "duration_seconds": 1.0,
                "trace_dir": str(trace_dir),
                "config": {
                    "rag_profile": "dag_fulltext_claim_bound",
                    "enable_fulltext_ingestion": True,
                    "enable_claim_bound_writer": True,
                    "evidence_store_path": str(evidence_db),
                },
            }
        ],
    )

    artifacts = write_eval_v2_artifacts(paths)
    summary = json.loads(artifacts["eval_summary_json"].read_text(encoding="utf-8"))
    gate = build_agent_output_gate(summary)

    assert summary["fulltext_required_count"] == 1
    assert summary["fulltext_trace_incomplete_count"] == 0
    assert summary["claim_bound_required_count"] == 1
    assert summary["claim_bound_artifact_missing_count"] == 0
    assert summary["evidence_store_document_count"] == 2
    assert summary["evidence_store_chunk_count"] == 3
    assert summary["evidence_store_retrieval_event_count"] == 1
    assert summary["evidence_store_chunk_score_count"] == 4
    assert summary["evidence_store_claim_count"] == 0
    assert summary["evidence_store_claim_support_count"] == 0
    assert {
        check["name"]: check["passed"] for check in gate["checks"]
    }["fulltext_rag_trace_complete_when_required"] is True
    assert {
        check["name"]: check["passed"] for check in gate["checks"]
    }["claim_bound_artifacts_complete_when_required"] is True
    assert {
        check["name"]: check["passed"] for check in gate["checks"]
    }["claim_verifier_trace_complete_when_required"] is True


def test_eval_v2_artifacts_track_claim_verifier_trace_health(tmp_path):
    paths = get_experiment_paths(tmp_path, "claim-verifier-health")
    trace_dir = paths["runs_dir"] / "traces" / "drb_069"
    trace_dir.mkdir(parents=True, exist_ok=True)
    evidence_db = trace_dir / "evidence.db"
    _write_minimal_evidence_store(
        evidence_db,
        documents=2,
        chunks=3,
        retrieval_events=1,
        chunk_scores=4,
        claims=2,
        claim_supports=3,
    )
    for artifact_name in (
        "run_manifest.json",
        "rag_metrics.json",
        "claims.json",
        "claim_evidence_bindings.json",
        "red_blue_audit.json",
        "coverage_claim_alignment_trace.json",
    ):
        payload = (
            {"coverage_claim_gap_count": 0, "claim_supported_coverage_count": 2}
            if artifact_name == "coverage_claim_alignment_trace.json"
            else {}
        )
        (trace_dir / artifact_name).write_text(
            json.dumps(payload),
            encoding="utf-8",
        )
    write_jsonl(
        paths["runs_dir"] / "results.jsonl",
        [
            {
                "id": "drb_069",
                "official_id": 69,
                "success": True,
                "error": None,
                "duration_seconds": 1.0,
                "trace_dir": str(trace_dir),
                "config": {
                    "rag_profile": "dag_fulltext_claim_bound",
                    "enable_fulltext_ingestion": True,
                    "enable_claim_level_verifier": True,
                    "red_blue_enabled": True,
                    "red_blue_mode": "lite",
                    "evidence_store_path": str(evidence_db),
                },
            }
        ],
    )

    artifacts = write_eval_v2_artifacts(paths)
    summary = json.loads(artifacts["eval_summary_json"].read_text(encoding="utf-8"))
    gate = build_agent_output_gate(summary)

    assert summary["claim_verifier_required_count"] == 1
    assert summary["claim_verifier_trace_incomplete_count"] == 0
    assert summary["coverage_claim_gap_count"] == 0
    assert summary["coverage_claim_supported_count"] == 2
    assert summary["evidence_store_claim_count"] == 2
    assert summary["evidence_store_claim_support_count"] == 3
    assert {
        check["name"]: check["passed"] for check in gate["checks"]
    }["claim_verifier_trace_complete_when_required"] is True


def test_agent_success_blocker_rejects_coverage_claim_alignment_gap(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")
    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
        claims=1,
        claim_supports=1,
    )
    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps([{"top_evidence": [{"evidence_id": "E1"}]}]),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_outline.json").write_text(
        json.dumps({"items": [{"claim": "supported"}]}),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text("{}", encoding="utf-8")
    (trace_dir / "claims.json").write_text("[]", encoding="utf-8")
    (trace_dir / "claim_evidence_bindings.json").write_text("[]", encoding="utf-8")
    (trace_dir / "red_blue_audit.json").write_text("{}", encoding="utf-8")
    (trace_dir / "coverage_claim_alignment_trace.json").write_text(
        json.dumps({"coverage_claim_gap_count": 1}),
        encoding="utf-8",
    )

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "enable_claim_level_verifier": True,
            "red_blue_enabled": True,
            "red_blue_mode": "full",
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker == "coverage_claim_alignment_gaps_for_claim_verifier_run"


def test_agent_success_blocker_allows_lite_coverage_claim_alignment_gap(tmp_path):
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "dag_plan.json").write_text("{}", encoding="utf-8")
    _write_minimal_evidence_store(
        trace_dir / "evidence.db",
        documents=1,
        chunks=1,
        retrieval_events=1,
        claims=1,
        claim_supports=1,
    )
    (trace_dir / "coverage_evidence_pack.json").write_text(
        json.dumps([{"top_evidence": [{"evidence_id": "E1"}]}]),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_outline.json").write_text(
        json.dumps({"items": [{"claim": "supported"}]}),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text("{}", encoding="utf-8")
    (trace_dir / "claims.json").write_text("[]", encoding="utf-8")
    (trace_dir / "claim_evidence_bindings.json").write_text("[]", encoding="utf-8")
    (trace_dir / "red_blue_audit.json").write_text("{}", encoding="utf-8")
    (trace_dir / "coverage_claim_alignment_trace.json").write_text(
        json.dumps({"coverage_claim_gap_count": 1}),
        encoding="utf-8",
    )

    blocker = _agent_success_blocker(
        final_report="# Report",
        trace_dir=trace_dir,
        config_snapshot={
            "enable_dag_research_planning": True,
            "rag_profile": "dag_fulltext_claim_bound",
            "enable_fulltext_ingestion": True,
            "enable_claim_bound_writer": True,
            "enable_claim_level_verifier": True,
            "red_blue_enabled": True,
            "red_blue_mode": "lite",
            "evidence_store_path": str(trace_dir / "evidence.db"),
        },
    )

    assert blocker is None


def test_official_eval_env_prefers_deepseek_pro(monkeypatch, tmp_path):
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.delenv("RACE_MODEL", raising=False)
    monkeypatch.delenv("FACT_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-key")

    env = _build_eval_env(tmp_path / "official_drb")

    assert env["LLM_BACKEND"] == "deepseek"
    assert env["RACE_MODEL"] == "deepseek-v4-flash"
    assert env["FACT_MODEL"] == "deepseek-v4-flash"


def test_ablation_config_combines_feature_source_and_verifier_profiles():
    config = build_ablation_config(
        feature_profile="A6",
        source_family_profile="web_memory",
        verifier_profile="standard",
        extra_configurable={"search_provider_chain": ["local_mock"]},
    )
    configurable = config["configurable"]

    assert configurable["enable_coverage_aware_writer"] is True
    assert configurable["retrieval_source_families"] == ["web", "memory"]
    assert configurable["red_blue_enabled"] is True
    assert configurable["red_blue_mode"] == "standard"
    assert configurable["search_provider_chain"] == ["local_mock"]


def test_controlled_eval_configs_bound_runtime_budgets():
    config_dir = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "drb_mini_eval"
        / "configs"
    )
    baseline = json.loads((config_dir / "baseline_controlled.json").read_text())
    candidate = json.loads((config_dir / "agentx_v2_controlled.json").read_text())

    for config in (baseline["configurable"], candidate["configurable"]):
        assert config["final_report_model"] == "deepseek:deepseek-v4-flash"
        assert config["provider_retry_attempts"] >= 2
        assert config["provider_timeout_seconds"] >= 120

    assert baseline["configurable"]["max_search_results"] <= 3
    assert baseline["configurable"]["max_content_length"] <= 25000
    assert baseline["configurable"]["final_report_model_max_tokens"] <= 6000
    assert baseline["configurable"]["max_researcher_iterations"] <= 3
    assert baseline["configurable"]["max_react_tool_calls"] <= 6
    assert candidate["configurable"]["max_search_results"] <= 4
    assert candidate["configurable"]["max_content_length"] <= 35000
    assert candidate["configurable"]["final_report_model_max_tokens"] <= 8000
    assert candidate["configurable"]["max_coverage_items"] <= 7
    assert candidate["configurable"]["max_results_per_source_family"] <= 4
    assert candidate["configurable"]["max_gap_repair_items"] <= 2
    assert candidate["configurable"]["max_dag_tasks"] <= 8
    assert candidate["configurable"]["enable_adaptive_task_search"] is False
    assert candidate["configurable"]["max_task_search_rounds"] == 1
    assert candidate["configurable"]["enable_dynamic_research_dag"] is False
    assert candidate["configurable"]["max_dynamic_revisions"] == 0
    assert candidate["configurable"]["max_total_dynamic_tasks"] == 0
    assert candidate["configurable"]["max_total_tasks"] <= 8
    assert candidate["configurable"]["enable_targeted_repair"] is False
    assert candidate["configurable"]["enable_fallback_dag_tasks"] is False


def test_fulltext_claim_bound_smoke_config_enables_trace_chain_without_verifier_cost():
    from open_deep_research.configuration import Configuration

    config_dir = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "drb_mini_eval"
        / "configs"
    )
    config = json.loads(
        (config_dir / "agentx_v2_fulltext_claim_bound_smoke.json").read_text()
    )
    configurable = config["configurable"]
    resolved = Configuration.from_runnable_config(config)

    assert configurable["rag_profile"] == "dag_fulltext_claim_bound"
    assert resolved.enable_fulltext_ingestion is True
    assert resolved.enable_chunk_level_evidence is True
    assert resolved.enable_hybrid_retrieval is True
    assert resolved.enable_claim_evidence_outline is True
    assert resolved.enable_claim_bound_writer is True
    assert resolved.enable_citation_render_trace is True
    assert resolved.red_blue_enabled is False
    assert resolved.enable_claim_level_verifier is False
    assert resolved.red_blue_enable_active_search is False
    assert resolved.enable_dynamic_research_dag is False
    assert resolved.enable_adaptive_task_search is False
    assert resolved.enable_fallback_dag_tasks is False
    assert resolved.max_documents_to_fetch_per_task <= 6
    assert resolved.max_retrieval_rounds == 1
    assert resolved.max_dag_tasks <= 7
    assert resolved.final_report_model == "deepseek:deepseek-v4-flash"
    assert resolved.final_report_context_budget <= 90000


def test_claim_verifier_lite_smoke_config_bounds_verifier_cost():
    from open_deep_research.configuration import Configuration

    config_dir = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "drb_mini_eval"
        / "configs"
    )
    config = json.loads(
        (config_dir / "agentx_v2_claim_verifier_lite_smoke.json").read_text()
    )
    configurable = config["configurable"]
    resolved = Configuration.from_runnable_config(config)

    assert configurable["rag_profile"] == "dag_fulltext_claim_bound"
    assert resolved.enable_fulltext_ingestion is True
    assert resolved.enable_claim_bound_writer is True
    assert resolved.enable_claim_level_verifier is True
    assert resolved.red_blue_enabled is True
    assert resolved.red_blue_mode == "lite"
    assert resolved.red_blue_max_claims <= 8
    assert resolved.red_blue_max_claims_to_verify <= 2
    assert resolved.red_blue_max_claims_to_revise <= 2
    assert resolved.red_blue_verify_only_risky_claims is True
    assert resolved.red_blue_enable_active_search is False
    assert resolved.red_blue_enable_iterative_retrieval is False
    assert resolved.red_blue_active_search_write_back is False
    assert resolved.enable_claim_level_gap_repair is False
    assert resolved.enable_dynamic_research_dag is False
    assert resolved.enable_adaptive_task_search is False
    assert resolved.max_documents_to_fetch_per_task <= 6
    assert resolved.max_retrieval_rounds == 1
    assert resolved.final_report_model == "deepseek:deepseek-v4-flash"


def test_full_verified_drb069_smoke_config_keeps_full_verifier_but_bounds_cost():
    from open_deep_research.configuration import Configuration

    config_dir = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "drb_mini_eval"
        / "configs"
    )
    config = json.loads(
        (config_dir / "agentx_v2_full_verified_drb069_smoke.json").read_text()
    )
    resolved = Configuration.from_runnable_config(config)

    assert resolved.rag_profile == "dag_fulltext_claim_bound_verified"
    assert resolved.enable_fulltext_ingestion is True
    assert resolved.enable_claim_bound_writer is True
    assert resolved.enable_claim_level_verifier is True
    assert resolved.enable_claim_level_gap_repair is True
    assert resolved.red_blue_enabled is True
    assert resolved.red_blue_mode == "full"
    assert resolved.red_blue_enable_active_search is True
    assert resolved.red_blue_enable_iterative_retrieval is True
    assert resolved.red_blue_active_search_write_back is True
    assert resolved.red_blue_max_claims <= 16
    assert resolved.red_blue_max_claims_to_verify <= 4
    assert resolved.red_blue_max_active_search_claims <= 2
    assert resolved.red_blue_max_full_claims <= 2
    assert resolved.max_claims_to_repair <= 2
    assert resolved.max_searches_per_claim == 1
    assert resolved.max_total_active_search <= 4
    assert resolved.max_iterative_retrieval_rounds <= 2
    assert resolved.enable_dynamic_research_dag is False
    assert resolved.enable_adaptive_task_search is False
    assert resolved.final_report_model == "deepseek:deepseek-v4-flash"


def test_config_snapshot_redacts_sensitive_values():
    config = {
        "search_api": "tavily",
        "embedding_api_key": "secret-key",
        "nested": {
            "access_token": "secret-token",
            "password": "secret-password",
            "safe": ["value", {"client_secret": "secret-client"}],
        },
    }

    redacted = _redact_sensitive_config(config)

    assert redacted["search_api"] == "tavily"
    assert redacted["embedding_api_key"] == "***REDACTED***"
    assert redacted["nested"]["access_token"] == "***REDACTED***"
    assert redacted["nested"]["password"] == "***REDACTED***"
    assert redacted["nested"]["safe"][1]["client_secret"] == "***REDACTED***"


def test_secret_like_strings_are_redacted_before_persisting_results():
    row = {
        "final_report": "safe text sk-testsecret123456789 should not persist",
        "nested": [
            "unchanged",
            {"note": "another sk-abcdEFGH12345678 token"},
            {"ordinary_text": "Task-Based models and task-oriented protocols"},
        ],
    }

    redacted = _redact_secret_like_strings(row)

    assert "sk-testsecret" not in redacted["final_report"]
    assert "***REDACTED_SECRET***" in redacted["final_report"]
    assert redacted["nested"][0] == "unchanged"
    assert redacted["nested"][1]["note"].endswith("token")
    assert "sk-abcd" not in redacted["nested"][1]["note"]
    assert redacted["nested"][2]["ordinary_text"] == (
        "Task-Based models and task-oriented protocols"
    )


def test_agent_run_outputs_are_written_for_partial_results(tmp_path):
    paths = get_experiment_paths(tmp_path, "partial-agent-run")
    trace_dir = paths["runs_dir"] / "traces" / "drb_008"
    trace_dir.mkdir(parents=True, exist_ok=True)
    results = [
        {
            "id": "drb_008",
            "official_id": 8,
            "success": False,
            "error": "agent_timeout_after_5s",
            "timed_out": True,
            "trace_dir": str(trace_dir),
            "config": {},
        }
    ]

    summary = _write_agent_run_outputs(
        paths=paths,
        results=results,
        experiment_name="partial-agent-run",
        config_file=None,
    )

    persisted_results = [
        json.loads(line)
        for line in (paths["runs_dir"] / "results.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]
    persisted_summary = json.loads(
        (paths["runs_dir"] / "summary.json").read_text(encoding="utf-8")
    )

    assert summary["question_count"] == 1
    assert persisted_summary["failure_count"] == 1
    assert persisted_results[0]["timed_out"] is True
    assert (paths["reports_dir"] / "eval_summary.json").exists()
    assert "agent_timeout_after_5s" in (
        paths["reports_dir"] / "badcase_analysis.md"
    ).read_text(encoding="utf-8")


def test_agent_run_question_filter_selects_fixed_questions():
    tasks = [{"id": 8}, {"id": 69}, {"id": 72}]

    assert _filter_tasks_by_question_ids(tasks, ["drb_072"]) == [{"id": 72}]

    try:
        _filter_tasks_by_question_ids(tasks, ["drb_999"])
    except ValueError as exc:
        assert "Unknown DRB mini-eval question ids" in str(exc)
    else:
        raise AssertionError("Expected unknown question id to be rejected.")


def test_mini_eval_default_evidence_store_is_question_scoped(tmp_path):
    paths = get_experiment_paths(tmp_path, "question-scoped-evidence")
    trace_dir = _resolve_question_trace_dir(
        paths,
        "drb_072",
        "thread-drb_072",
        {},
    )

    assert trace_dir.endswith("runs/traces/drb_072")
    assert _resolve_question_evidence_store_path(trace_dir).endswith(
        "runs/traces/drb_072/evidence.db"
    )


def test_resume_agent_rows_reuse_only_successful_prior_results(tmp_path):
    paths = get_experiment_paths(tmp_path, "resume-agent")
    write_jsonl(
        paths["runs_dir"] / "results.jsonl",
        [
            {
                "id": "drb_008",
                "success": True,
                "final_report": "finished report",
            },
            {
                "id": "drb_069",
                "success": False,
                "error": "agent_timeout_after_5s",
            },
        ],
    )

    resumable = _load_resumable_success_rows(paths)

    assert set(resumable) == {"drb_008"}
    assert resumable["drb_008"]["resumed"] is True
    assert resumable["drb_008"]["final_report"] == "finished report"


def test_resume_agent_row_requires_matching_contract_and_manifest(tmp_path):
    trace_dir = tmp_path / "traces" / "drb_008"
    trace_dir.mkdir(parents=True)
    manifest_path = trace_dir / "run_manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    expected = {
        "id": "drb_008",
        "official_id": 8,
        "prompt": "question prompt",
        "thread_id": "exp-drb_008",
        "trace_dir": str(trace_dir),
        "config": {"search_api": "tavily"},
    }
    prior = {
        **expected,
        "success": True,
        "final_report": "finished report",
        "run_manifest_path": str(manifest_path),
    }

    assert _can_resume_agent_row(prior, expected) is True
    assert _can_resume_agent_row(
        {**prior, "config": {"search_api": "local_mock"}},
        expected,
    ) is False
    assert _can_resume_agent_row({**prior, "prompt": "different prompt"}, expected) is False
    assert _can_resume_agent_row(
        {**prior, "run_manifest_path": str(trace_dir / "missing.json")},
        expected,
    ) is False
    (trace_dir / "dag_issues.json").write_text(
        json.dumps([{"type": "dag_supervisor_fallback"}]),
        encoding="utf-8",
    )
    assert _can_resume_agent_row(
        {
            **prior,
            "config": {"search_api": "tavily", "enable_dag_research_planning": True},
        },
        {
            **expected,
            "config": {"search_api": "tavily", "enable_dag_research_planning": True},
        },
    ) is False


def test_metric_acceptance_report_passes_for_complete_improved_candidate(tmp_path):
    baseline = {
        "question_ids": ["drb_008", "drb_069", "drb_072"],
        "required_question_ids": ["drb_008", "drb_069", "drb_072"],
        "all_fixed_questions_present": True,
        "run_success_rate": 1.0,
        "mock_provider_count": 0,
        "run_manifest_missing_count": 0,
        "dag_supervisor_fallback_count": 0,
        "source_constraint_violation_count": 0,
        "timed_out_count": 0,
        "latency_budget_overrun_count": 0,
        "task_budget_overrun_count": 0,
        "retry_budget_overrun_count": 0,
        "official_summary": {
            "race": {
                "metrics": {
                    "Overall Score": 0.70,
                    "Comprehensiveness": 0.60,
                    "Instruction Following": 0.80,
                }
            },
            "fact": {"metrics": {"valid_rate": 0.90}},
            "red_blue": {"metrics": {"unsupported_claim_rate": 0.10}},
        },
    }
    candidate = {
        **baseline,
        "official_summary": {
            "race": {
                "metrics": {
                    "Overall Score": 0.75,
                    "Comprehensiveness": 0.65,
                    "Instruction Following": 0.83,
                }
            },
            "fact": {"metrics": {"valid_rate": 0.89}},
            "red_blue": {"metrics": {"unsupported_claim_rate": 0.09}},
        },
    }

    report = build_metric_acceptance_report(
        baseline_summary=baseline,
        candidate_summary=candidate,
    )

    assert report["status"] == "passed"
    assert all(check["passed"] for check in report["checks"])

    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    output_path = tmp_path / "metric_acceptance.json"
    baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

    persisted = write_metric_acceptance_report(
        baseline_summary_path=baseline_path,
        candidate_summary_path=candidate_path,
        output_path=output_path,
    )

    assert persisted["status"] == "passed"
    assert output_path.exists()


def test_metric_acceptance_report_fails_for_incomplete_or_contaminated_candidate():
    baseline = {
        "question_ids": ["drb_008", "drb_069", "drb_072"],
        "required_question_ids": ["drb_008", "drb_069", "drb_072"],
        "all_fixed_questions_present": True,
        "run_success_rate": 1.0,
        "mock_provider_count": 0,
        "run_manifest_missing_count": 0,
        "official_summary": {
            "race": {
                "metrics": {
                    "overall": 0.70,
                    "comprehensiveness": 0.60,
                    "instruction_following": 0.80,
                }
            },
            "fact": {"metrics": {"valid_rate": 0.90}},
        },
    }
    candidate = {
        "question_ids": ["drb_008", "drb_069"],
        "required_question_ids": ["drb_008", "drb_069", "drb_072"],
        "all_fixed_questions_present": False,
        "run_success_rate": 0.5,
        "mock_provider_count": 2,
        "run_manifest_missing_count": 1,
        "source_constraint_violation_count": 1,
        "timed_out_count": 1,
        "latency_budget_overrun_count": 1,
        "task_budget_overrun_count": 1,
        "retry_budget_overrun_count": 1,
        "official_summary": {"race": {"metrics": {"overall": 0.65}}},
    }

    report = build_metric_acceptance_report(
        baseline_summary=baseline,
        candidate_summary=candidate,
    )
    failed_checks = {
        check["name"] for check in report["checks"] if not check["passed"]
    }

    assert report["status"] == "failed"
    assert "all_fixed_questions_present" in failed_checks
    assert "no_mock_provider_contamination" in failed_checks
    assert "all_run_manifests_present" in failed_checks
    assert "no_source_constraint_violations" in failed_checks
    assert "no_timed_out_questions" in failed_checks
    assert "no_latency_budget_overruns" in failed_checks
    assert "no_task_budget_overruns" in failed_checks
    assert "run_success_rate_stable" in failed_checks
    assert "race_overall_improves" in failed_checks
    assert "fact_valid_rate_non_regression" in failed_checks


def test_failed_gate_report_records_official_eval_errors(tmp_path):
    baseline = {
        "question_ids": ["drb_008", "drb_069", "drb_072"],
        "required_question_ids": ["drb_008", "drb_069", "drb_072"],
        "all_fixed_questions_present": True,
        "run_success_rate": 1.0,
        "mock_provider_count": 0,
        "run_manifest_missing_count": 0,
        "official_summary": {"race": {"metrics": {"overall": 0.5}}},
    }
    candidate = {
        **baseline,
        "official_summary": {"race": {"metrics": {"overall": 0.6}}},
    }
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    output_path = tmp_path / "metric_acceptance_report.json"
    baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

    report = _write_failed_gate_with_errors(
        baseline_summary_path=baseline_path,
        candidate_summary_path=candidate_path,
        gate_output=output_path,
        official_eval_errors={"candidate": "FACT failed"},
    )

    persisted = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert persisted["official_eval_errors"] == {"candidate": "FACT failed"}


def test_agent_output_gate_requires_complete_clean_successful_run():
    clean_summary = {
        "all_fixed_questions_present": True,
        "run_success_rate": 1.0,
        "mock_provider_count": 0,
        "run_manifest_missing_count": 0,
        "source_constraint_violation_count": 0,
        "timed_out_count": 0,
        "latency_budget_overrun_count": 0,
        "task_budget_overrun_count": 0,
        "retry_budget_overrun_count": 0,
        "fulltext_trace_incomplete_count": 0,
        "claim_bound_artifact_missing_count": 0,
        "question_ids": ["drb_008", "drb_069", "drb_072"],
    }
    dirty_summary = {
        "all_fixed_questions_present": False,
        "run_success_rate": 0.67,
        "mock_provider_count": 1,
        "run_manifest_missing_count": 1,
        "dag_supervisor_fallback_count": 1,
        "source_constraint_violation_count": 2,
        "timed_out_count": 1,
        "latency_budget_overrun_count": 1,
        "task_budget_overrun_count": 1,
        "retry_budget_overrun_count": 1,
        "fulltext_trace_incomplete_count": 1,
        "claim_bound_artifact_missing_count": 1,
        "question_ids": ["drb_008", "drb_069"],
    }

    clean_gate = build_agent_output_gate(clean_summary)
    dirty_gate = build_agent_output_gate(dirty_summary)
    failed_checks = {
        check["name"] for check in dirty_gate["checks"] if not check["passed"]
    }

    assert clean_gate["status"] == "passed"
    assert dirty_gate["status"] == "failed"
    assert "all_fixed_questions_present" in failed_checks
    assert "all_questions_succeeded" in failed_checks
    assert "no_mock_provider_contamination" in failed_checks
    assert "no_dag_supervisor_fallbacks" in failed_checks
    assert "fulltext_rag_trace_complete_when_required" in failed_checks
    assert "claim_bound_artifacts_complete_when_required" in failed_checks
    assert "all_run_manifests_present" in failed_checks
    assert "no_timed_out_questions" in failed_checks
    assert "no_latency_budget_overruns" in failed_checks
    assert "no_task_budget_overruns" in failed_checks
    assert "no_source_constraint_violations" in failed_checks


def test_agent_output_gate_can_skip_source_constraint_for_baseline():
    baseline_like_summary = {
        "all_fixed_questions_present": True,
        "run_success_rate": 1.0,
        "mock_provider_count": 0,
        "run_manifest_missing_count": 0,
        "source_constraint_violation_count": 2,
        "timed_out_count": 0,
        "latency_budget_overrun_count": 0,
        "task_budget_overrun_count": 0,
        "retry_budget_overrun_count": 0,
        "question_ids": ["drb_008", "drb_069", "drb_072"],
    }

    gate = build_agent_output_gate(
        baseline_like_summary,
        require_source_constraints=False,
    )
    check_names = {check["name"] for check in gate["checks"]}

    assert gate["status"] == "passed"
    assert gate["source_constraints_required"] is False
    assert "no_source_constraint_violations" not in check_names


def test_metric_gate_pair_dry_run_outputs_plan(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "tests/drb_mini_eval/run_metric_gate_pair.py",
            "--experiment-prefix",
            "gate-smoke",
            "--output-dir",
            str(tmp_path),
            "--resume-agent",
            "--dry-run",
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        check=True,
        capture_output=True,
        text=True,
    )
    plan = json.loads(result.stdout)

    assert plan["baseline_experiment"] == "gate-smoke-baseline"
    assert plan["candidate_experiment"] == "gate-smoke-agentx-v2"
    assert plan["dry_run"] is True
    assert plan["resume_agent"] is True
    assert plan["gate_output"].endswith("metric_acceptance_report.json")
