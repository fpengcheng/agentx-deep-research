import json

from open_deep_research.configuration import Configuration
from open_deep_research.manifest import build_run_manifest, write_run_manifest
from open_deep_research.reliability import (
    build_reliability_traces,
    write_fallback_trace,
    write_provider_error_trace,
    write_provider_health_trace,
)


def test_build_reliability_traces_from_broker_fallbacks():
    traces = build_reliability_traces(
        [
            {
                "task_id": "T1",
                "coverage_ids": ["COV_001"],
                "preferred_source_families": ["academic", "memory", "web"],
                "actual_source_families": ["web"],
                "fallbacks": [
                    {
                        "source_family": "academic",
                        "reason": "source family provider not configured",
                    },
                    {
                        "source_family": "memory",
                        "reason": "retrieval_status=failed",
                    },
                ],
                "results_by_family": {"memory": 0, "web": 3},
                "provider_by_family": {"memory": "evidence_memory", "web": "local_mock"},
                "retrieval_status": "success",
            }
        ]
    )
    payload = traces.to_dict()

    assert payload["provider_health_trace"][0]["provider"] == "evidence_memory"
    assert payload["provider_health_trace"][0]["status"] == "unhealthy"
    assert payload["provider_health_trace"][1]["provider"] == "local_mock"
    assert payload["provider_health_trace"][1]["status"] == "healthy"
    assert payload["provider_error_trace"][0]["error_type"] == "provider_unconfigured"
    assert payload["provider_error_trace"][1]["error_type"] == "retrieval_failed"
    assert payload["fallback_trace"][0]["from_source_family"] == "academic"
    assert payload["fallback_trace"][0]["to_source_family"] == "memory"


def test_reliability_trace_writers_accept_dataclass_records(tmp_path):
    traces = build_reliability_traces(
        [
            {
                "task_id": "T1",
                "coverage_ids": [],
                "preferred_source_families": ["memory"],
                "actual_source_families": [],
                "fallbacks": [
                    {"source_family": "memory", "reason": "memory recall disabled"}
                ],
                "results_by_family": {"memory": 0},
                "provider_by_family": {"memory": "evidence_memory"},
                "retrieval_status": "failed",
                "error": "No executable source family produced evidence.",
            }
        ]
    )

    health_path = write_provider_health_trace(
        traces.provider_health_trace,
        str(tmp_path / "provider_health_trace.json"),
    )
    error_path = write_provider_error_trace(
        traces.provider_error_trace,
        str(tmp_path / "provider_error_trace.json"),
    )
    fallback_path = write_fallback_trace(
        traces.fallback_trace,
        str(tmp_path / "fallback_trace.json"),
    )

    assert json.loads(health_path.read_text(encoding="utf-8"))[0]["status"] == "unhealthy"
    assert json.loads(error_path.read_text(encoding="utf-8"))[-1]["provider"] == "broker"
    assert json.loads(fallback_path.read_text(encoding="utf-8"))[0]["reason"]


def test_run_manifest_marks_present_and_missing_artifacts(tmp_path):
    (tmp_path / "dag_plan.json").write_text("{}", encoding="utf-8")
    (tmp_path / "task_plan.json").write_text("{}", encoding="utf-8")
    (tmp_path / "budget_trace.json").write_text("{}", encoding="utf-8")
    (tmp_path / "coverage_trace.json").write_text("{}", encoding="utf-8")

    manifest = build_run_manifest(
        run_id="test-run",
        trace_dir=tmp_path,
        configurable=Configuration(
            enable_provider_reliability_policy=True,
            enable_run_manifest=True,
            search_provider_chain=["local_mock"],
        ),
        extra={"plan_id": "plan-1"},
    )
    manifest_path = write_run_manifest(manifest, str(tmp_path / "run_manifest.json"))

    artifacts = {artifact["name"]: artifact for artifact in manifest["artifacts"]}
    assert manifest["run_id"] == "test-run"
    assert manifest["config_snapshot"]["search_provider_chain"] == "local_mock"
    assert artifacts["dag_plan.json"]["status"] == "present"
    assert artifacts["task_plan.json"]["status"] == "present"
    assert artifacts["budget_trace.json"]["status"] == "present"
    assert artifacts["coverage_trace.json"]["status"] == "present"
    assert artifacts["retrieval_trace.json"]["status"] == "missing"
    assert artifacts["ingestion_trace.json"]["status"] == "missing"
    assert artifacts["claim_evidence_bindings.json"]["status"] == "missing"
    assert artifacts["active_search_trace.json"]["status"] == "missing"
    assert artifacts["iterative_retrieval_trace.json"]["status"] == "missing"
    assert manifest["artifact_counts"]["present"] == 4
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["extra"]["plan_id"] == "plan-1"
