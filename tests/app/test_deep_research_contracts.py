from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.deep_research_contracts.application.artifact_contract_service import (
    ArtifactContractService,
)
from open_deep_research_app.deep_research_contracts.application.baseline_snapshot_service import (
    BaselineSnapshotService,
)
from open_deep_research_app.deep_research_contracts.application.contract_rebuild_service import (
    ContractRebuildService,
)
from open_deep_research_app.ui_read_models.application.report_view_service import (
    ReportViewService,
)
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)

NOW = "2026-01-01T00:00:00+00:00"


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _setup_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    trace_dir = tmp_path / "trace"
    artifact_dir = tmp_path / "artifacts"
    trace_dir.mkdir()
    artifact_dir.mkdir()
    evidence_db = tmp_path / "evidence.db"
    child_evidence_db = tmp_path / "child_evidence.db"
    _seed_evidence_db(evidence_db)
    _seed_child_evidence_db(child_evidence_db)
    _seed_files(trace_dir, artifact_dir)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces "
            "(workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Workspace', 'active', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_plans "
            "(research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp1', 'w1', 'Plan', 'active', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, "
            "status, content_json, content_hash, generation_method, created_at, updated_at) "
            "VALUES ('pv1', 'rp1', 'w1', 1, 'confirmed', '{}', 'planhash', 'manual', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO coverage_plans "
            "(coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp1', 'w1', 'rp1', 'active', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at) "
            "VALUES ('cv1', 'cp1', 'w1', 'rp1', 'pv1', 1, 'confirmed', 'covhash', "
            "'manual', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_input_snapshots "
            "(snapshot_id, schema_version, compiler_version, workspace_id, "
            "research_plan_id, plan_version_id, plan_content_hash, coverage_plan_id, "
            "coverage_version_id, coverage_content_hash, settings_version_id, "
            "source_scope_json, research_brief_override, coverage_plan_override_json, "
            "coverage_dependency_order_json, compile_diagnostics_json, checksum, created_at) "
            "VALUES ('snap1', '1.0', 'v1', 'w1', 'rp1', 'pv1', 'planhash', "
            "'cp1', 'cv1', 'covhash', 'settings1', '{}', 'brief', '{}', '[]', '[]', "
            "'snapchecksum', ?)",
            (NOW,),
        )
        conn.execute(
            "INSERT INTO research_runs "
            "(research_run_id, workspace_id, snapshot_id, status, outcome, "
            "current_attempt_id, current_attempt_number, final_report_artifact_id, "
            "created_at, updated_at, completed_at) "
            "VALUES ('run1', 'w1', 'snap1', 'completed', 'complete', 'attempt1', 1, "
            "'rfa-final', ?, ?, ?)",
            (NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_runs "
            "(research_run_id, workspace_id, snapshot_id, status, outcome, "
            "current_attempt_id, current_attempt_number, final_report_artifact_id, "
            "created_at, updated_at, completed_at) "
            "VALUES ('child1', 'w1', 'snap1', 'completed', 'complete', "
            "'child-attempt1', 1, NULL, ?, ?, '2026-01-02T00:00:00+00:00')",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_attempts "
            "(attempt_id, research_run_id, attempt_number, status, evidence_store_path, "
            "trace_dir, artifact_dir, created_at, started_at, finished_at) "
            "VALUES ('attempt1', 'run1', 1, 'completed', ?, ?, ?, ?, ?, ?)",
            (str(evidence_db), str(trace_dir), str(artifact_dir), NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_attempts "
            "(attempt_id, research_run_id, attempt_number, status, evidence_store_path, "
            "trace_dir, artifact_dir, created_at, started_at, finished_at) "
            "VALUES ('child-attempt1', 'child1', 1, 'completed', ?, NULL, NULL, "
            "?, ?, '2026-01-02T00:00:00+00:00')",
            (str(child_evidence_db), NOW, NOW),
        )
        for artifact_type in ("final_report", "engine_result"):
            conn.execute(
                "INSERT INTO research_run_artifacts "
                "(artifact_id, research_run_id, attempt_id, artifact_type, schema_version, "
                "content_json, content_text, file_path, checksum, metadata_json, created_at) "
                "VALUES (?, 'run1', 'attempt1', ?, '1.0', '{}', NULL, NULL, "
                "'checksum', '{}', ?)",
                (f"rfa-{artifact_type}", artifact_type, NOW),
            )
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, "
            "source_set_checksum, report_checksum, final_report_artifact_id, "
            "composite_coverage_artifact_id, evidence_index_artifact_id, "
            "citation_map_artifact_id, created_at, updated_at, completed_at) "
            "VALUES ('rv1', 'w1', 'run1', 1, 'completed', 'sourceset1', "
            "'reporthash', 'rv-final', 'rv-coverage', 'rv-evidence', 'rv-citations', "
            "?, ?, ?)",
            (NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO report_version_sources "
            "(report_version_source_id, report_version_id, research_run_id, attempt_id, "
            "source_role, selection_order, include_evidence, include_trace, created_at) "
            "VALUES ('rvs1', 'rv1', 'run1', 'attempt1', 'root', 0, 1, 1, ?)",
            (NOW,),
        )
        conn.execute(
            "INSERT INTO report_version_artifacts "
            "(artifact_id, report_version_id, artifact_type, schema_version, content_json, "
            "content_text, file_path, checksum, metadata_json, created_at) "
            "VALUES ('rv-final', 'rv1', 'final_report', '1.0', NULL, 'Report', NULL, "
            "'hash', '{}', ?)",
            (NOW,),
        )
        conn.execute(
            "INSERT INTO report_version_artifacts "
            "(artifact_id, report_version_id, artifact_type, schema_version, content_json, "
            "content_text, file_path, checksum, metadata_json, created_at) "
            "VALUES ('rv-coverage', 'rv1', 'composite_coverage', '1.0', ?, NULL, NULL, "
            "'hash', '{}', ?)",
            (
                json.dumps(
                    {
                        "coverage_summary": {
                            "total": 1,
                            "covered": 1,
                            "weak": 0,
                            "missing": 0,
                            "pending": 0,
                            "coverage_ratio": 1.0,
                        },
                        "items": [
                            {
                                "coverage_item_id": "cov1",
                                "item_key": "cov1",
                                "title": "Coverage",
                                "status": "covered",
                                "evidence_count": 1,
                            }
                        ],
                    }
                ),
                NOW,
            ),
        )
        conn.execute(
            "INSERT INTO report_version_artifacts "
            "(artifact_id, report_version_id, artifact_type, schema_version, content_json, "
            "content_text, file_path, checksum, metadata_json, created_at) "
            "VALUES ('rv-evidence', 'rv1', 'evidence_index', '1.0', ?, NULL, NULL, "
            "'hash', '{}', ?)",
            (json.dumps({"entries": [{"is_external_source": True, "search_provider": "tavily"}]}), NOW),
        )
        conn.execute(
            "INSERT INTO report_version_artifacts "
            "(artifact_id, report_version_id, artifact_type, schema_version, content_json, "
            "content_text, file_path, checksum, metadata_json, created_at) "
            "VALUES ('rv-citations', 'rv1', 'citation_map', '1.0', ?, NULL, NULL, "
            "'hash', '{}', ?)",
            (
                json.dumps(
                    {
                        "citation_count": 1,
                        "parent_citation_count": 1,
                        "child_citation_count": 0,
                        "citations": [{"citation_key": "C1", "marker": "[1]"}],
                    }
                ),
                NOW,
            ),
        )
        conn.execute(
            "INSERT INTO research_run_sources "
            "(run_source_id, workspace_id, research_run_id, document_id, source_origin, "
            "fetch_status, parse_status, created_at, updated_at) "
            "VALUES ('rs1', 'w1', 'run1', 'doc1', 'external_web', 'success', "
            "'success', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_candidate_sources "
            "(candidate_source_id, workspace_id, research_run_id, source_origin, "
            "decision, discovered_at, updated_at) "
            "VALUES ('cand1', 'w1', 'run1', 'external_web', 'accepted', ?, ?)",
            (NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_run_sources "
            "(run_source_id, workspace_id, research_run_id, document_id, source_origin, "
            "fetch_status, parse_status, created_at, updated_at) "
            "VALUES ('child-rs1', 'w1', 'child1', 'doc1', 'external_web', 'success', "
            "'success', ?, ?), "
            "('child-rs2', 'w1', 'child1', 'doc2', 'external_web', 'success', "
            "'success', ?, ?)",
            (NOW, NOW, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO research_run_relations "
            "(root_run_id, parent_run_id, child_run_id, relation_type, "
            "target_coverage_ids_json, source_task_ids_json, rerun_reason, created_at) "
            "VALUES ('run1', 'run1', 'child1', 'coverage_rerun', "
            "'[\"cov1\"]', '[]', 'Improve weak coverage', ?)",
            (NOW,),
        )
        conn.commit()
    return db_path


def _seed_files(trace_dir: Path, artifact_dir: Path) -> None:
    _write_json(
        trace_dir / "canonical_effective_config.json",
        {
            "depth": "deep",
            "rag_profile": "dag_fulltext_claim_bound",
            "red_blue_mode": "off",
        },
    )
    _write_json(trace_dir / "resolved_model_matrix.json", {"resolved_model_matrix": {}})
    _write_json(trace_dir / "run_manifest.json", {"run_id": "run1"})
    for filename in (
        "coverage_trace.json",
        "retrieval_trace.json",
        "claim_evidence_outline.json",
        "citation_render_trace.json",
    ):
        _write_json(trace_dir / filename, {"items": []})
    _write_json(
        trace_dir / "source_routing_trace.json",
        {
            "schema_version": "agentx_source_routing_trace_v1",
            "source_mode": "web_for_gaps",
            "routes": [
                {
                    "task_id": "T1",
                    "query": "example",
                    "coverage_ids": ["cov1"],
                    "source_mode": "web_for_gaps",
                    "workspace_allowed": True,
                    "external_allowed": True,
                    "external_invoked": False,
                    "workspace_result_count": 6,
                    "final_result_count": 6,
                    "source_policy": {
                        "allowed_source_families": ["official_doc"],
                        "excluded_source_families": ["blog"],
                    },
                    "frozen_document_ids": ["doc1"],
                    "requested_allowed_document_ids": ["doc1"],
                }
            ],
        },
    )
    _write_json(artifact_dir / "artifact_manifest.json", {"artifacts": []})


def _seed_evidence_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE documents (document_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE evidence_chunks (chunk_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE claims (claim_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE claim_support (claim_id TEXT, chunk_id TEXT)")
        conn.execute("INSERT INTO documents VALUES ('doc1')")
        conn.execute("INSERT INTO evidence_chunks VALUES ('chunk1')")
        conn.execute("INSERT INTO claims VALUES ('claim1')")
        conn.execute("INSERT INTO claim_support VALUES ('claim1', 'chunk1')")
        conn.commit()
    finally:
        conn.close()


def _seed_child_evidence_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE documents (document_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE evidence_chunks (chunk_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE evidence (evidence_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE claims (claim_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE claim_support (claim_id TEXT, chunk_id TEXT)")
        conn.execute("INSERT INTO documents VALUES ('doc1')")
        conn.execute("INSERT INTO documents VALUES ('doc2')")
        conn.execute("INSERT INTO evidence_chunks VALUES ('chunk1')")
        conn.execute("INSERT INTO evidence_chunks VALUES ('chunk2')")
        conn.execute("INSERT INTO evidence VALUES ('ev1')")
        conn.execute("INSERT INTO evidence VALUES ('ev2')")
        conn.execute("INSERT INTO claims VALUES ('claim1')")
        conn.execute("INSERT INTO claims VALUES ('claim2')")
        conn.execute("INSERT INTO claim_support VALUES ('claim1', 'chunk1')")
        conn.execute("INSERT INTO claim_support VALUES ('claim2', 'chunk2')")
        conn.commit()
    finally:
        conn.close()


def _attempt_trace_dir(db_path: Path) -> Path:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT trace_dir FROM research_attempts WHERE attempt_id = 'attempt1'"
        ).fetchone()
    return Path(str(row["trace_dir"]))


def test_deep_research_contract_migrations_create_contract_and_graph_tables(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert "research_artifact_contracts" in tables
    assert "report_baseline_snapshots" in tables
    assert "report_claim_graph_items" in tables
    assert "report_citation_graph_items" in tables
    assert "source_lifecycle_events" in tables
    assert "repair_merge_summaries" in tables


def test_artifact_contract_and_baseline_are_persisted_and_readable(tmp_path: Path):
    db_path = _setup_db(tmp_path)

    contract = ArtifactContractService(db_path).build_latest_for_run(
        workspace_id="w1",
        research_run_id="run1",
    )
    assert contract is not None
    assert contract.status.value == "pass"
    assert contract.depth == "deep"

    baseline = BaselineSnapshotService(db_path).build_for_report("rv1")
    assert baseline is not None
    assert baseline.baseline_status.value in {"complete", "partial"}
    assert baseline.source_summary["run_source_count"] == 1
    assert baseline.evidence_summary["chunk_count"] == 1
    assert baseline.citation_summary["citation_count"] == 1

    run_view = ResearchRunViewService(db_path).build_detail("w1", "run1")
    assert run_view.artifact_contract is not None
    assert run_view.artifact_contract.status == "pass"
    assert run_view.source_scope_enforcement is not None
    assert run_view.source_scope_enforcement.source_mode == "web_for_gaps"
    assert run_view.source_scope_enforcement.external_suppressed_route_count == 1
    assert run_view.source_scope_enforcement.allowed_source_families == [
        "official_doc"
    ]

    report_view = ReportViewService(db_path).build_full_view("w1", "rv1")
    assert report_view.baseline_snapshot is not None
    assert report_view.baseline_snapshot.source_summary["run_source_count"] == 1
    assert report_view.artifact_contract is not None
    assert report_view.header_summary.baseline_status in {"complete", "partial"}
    assert report_view.header_summary.artifact_contract_status == "pass"


def test_contract_rebuild_service_rebuilds_historical_run_and_report(tmp_path: Path):
    db_path = _setup_db(tmp_path)

    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_artifact_contracts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM report_baseline_snapshots").fetchone()[0] == 0

    service = ContractRebuildService(db_path)
    run_result = service.rebuild_run_contract(
        workspace_id="w1",
        research_run_id="run1",
    )
    assert run_result.target_type == "research_run"
    assert run_result.artifact_contract_status == "pass"

    report_result = service.rebuild_report_baseline(
        workspace_id="w1",
        report_version_id="rv1",
    )
    assert report_result.target_type == "report_version"
    assert report_result.artifact_contract_status == "pass"
    assert report_result.baseline_status in {"complete", "partial"}
    assert report_result.claim_graph_count == 1
    assert report_result.citation_graph_count == 1

    run_view = ResearchRunViewService(db_path).build_detail("w1", "run1")
    assert run_view.artifact_contract is not None
    assert run_view.artifact_contract.status == "pass"

    report_view = ReportViewService(db_path).build_full_view("w1", "rv1")
    assert report_view.baseline_snapshot is not None
    assert report_view.artifact_contract is not None
    assert len(report_view.claim_graph_items) == 1
    assert len(report_view.citation_graph_items) == 1
    assert report_view.claim_graph_items[0].claim_id == "claim1"
    assert report_view.citation_graph_items[0].citation_key == "C1"
    assert report_view.header_summary.artifact_contract_status == "pass"
    assert report_view.header_summary.claim_graph_status == "complete"
    assert report_view.header_summary.citation_graph_status == "complete"


def test_artifact_contract_uses_verified_profile_matrix(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    trace_dir = _attempt_trace_dir(db_path)
    service = ArtifactContractService(db_path)

    _write_json(
        trace_dir / "canonical_effective_config.json",
        {
            "depth": "verified_lite",
            "rag_profile": "dag_fulltext_claim_bound_verified",
            "red_blue_enabled": True,
            "red_blue_mode": "lite",
            "red_blue_enable_active_search": False,
            "red_blue_enable_iterative_retrieval": False,
        },
    )
    _write_json(trace_dir / "red_blue_audit.json", {"status": "success"})
    _write_json(trace_dir / "claim_evidence_bindings.json", {"claim_bindings": []})
    for optional_name in ("active_search_trace.json", "iterative_retrieval_trace.json"):
        optional_path = trace_dir / optional_name
        if optional_path.exists():
            optional_path.unlink()

    lite_contract = service.build_latest_for_run(
        workspace_id="w1",
        research_run_id="run1",
    )
    assert lite_contract is not None
    lite_required_names = {item["name"] for item in lite_contract.required_artifacts}
    assert "red_blue_audit.json" in lite_required_names
    assert "claim_evidence_bindings.json" in lite_required_names
    assert "active_search_trace.json" not in lite_required_names
    assert "iterative_retrieval_trace.json" not in lite_required_names
    assert lite_contract.status.value == "pass"

    _write_json(
        trace_dir / "canonical_effective_config.json",
        {
            "depth": "verified_standard",
            "rag_profile": "dag_fulltext_claim_bound_verified",
            "red_blue_enabled": True,
            "red_blue_mode": "standard",
            "red_blue_enable_active_search": True,
            "red_blue_enable_iterative_retrieval": False,
        },
    )
    _write_json(trace_dir / "active_search_trace.json", {"enabled": True})

    standard_contract = service.build_latest_for_run(
        workspace_id="w1",
        research_run_id="run1",
    )
    assert standard_contract is not None
    standard_required_names = {
        item["name"] for item in standard_contract.required_artifacts
    }
    assert "active_search_trace.json" in standard_required_names
    assert "iterative_retrieval_trace.json" not in standard_required_names
    assert standard_contract.status.value == "pass"

    _write_json(
        trace_dir / "canonical_effective_config.json",
        {
            "depth": "verified_full",
            "rag_profile": "dag_fulltext_claim_bound_verified",
            "red_blue_enabled": True,
            "red_blue_mode": "full",
            "red_blue_enable_active_search": True,
            "red_blue_enable_iterative_retrieval": True,
        },
    )
    iterative_path = trace_dir / "iterative_retrieval_trace.json"
    if iterative_path.exists():
        iterative_path.unlink()

    full_contract = service.build_latest_for_run(
        workspace_id="w1",
        research_run_id="run1",
    )
    assert full_contract is not None
    full_required_names = {item["name"] for item in full_contract.required_artifacts}
    assert "iterative_retrieval_trace.json" in full_required_names
    assert full_contract.status.value == "fail"
    assert "missing:iterative_retrieval_trace.json" in full_contract.failures


def test_source_lifecycle_rebuild_persists_event_timeline(tmp_path: Path):
    db_path = _setup_db(tmp_path)

    service = ContractRebuildService(db_path)
    result = service.rebuild_run_source_lifecycle(
        workspace_id="w1",
        research_run_id="run1",
    )

    assert result.target_type == "source_lifecycle"
    assert result.source_lifecycle_event_count is not None
    assert result.source_lifecycle_event_count > 0
    assert result.warnings

    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT event_type, event_status, payload_json "
            "FROM source_lifecycle_events WHERE research_run_id = 'run1'"
        ).fetchall()
    event_types = {str(row["event_type"]) for row in rows}
    assert "discovered" in event_types
    assert "fetched" in event_types
    assert any(
        json.loads(str(row["payload_json"])).get("sync_source")
        == "read_model_rebuild"
        for row in rows
    )

    run_view = ResearchRunViewService(db_path).build_detail("w1", "run1")
    assert run_view.source_lifecycle_timeline
    assert run_view.source_lifecycle_timeline[0].sync_source == "read_model_rebuild"


def test_repair_merge_summary_rebuild_persists_parent_child_delta(tmp_path: Path):
    db_path = _setup_db(tmp_path)

    service = ContractRebuildService(db_path)
    result = service.rebuild_run_repair_summary(
        workspace_id="w1",
        research_run_id="run1",
    )

    assert result.target_type == "repair_merge_summary"
    assert result.repair_summary_count == 1

    run_view = ResearchRunViewService(db_path).build_detail("w1", "run1")
    assert len(run_view.repair_merge_summaries) == 1
    summary = run_view.repair_merge_summaries[0]
    assert summary.child_run_id == "child1"
    assert summary.relation_type == "coverage_rerun"
    assert summary.target_coverage_ids == ["cov1"]
    assert summary.source_delta["delta"] == 1
    assert summary.evidence_delta["delta"] == 2
    assert summary.claim_delta["delta"] == 1
    assert summary.report_staleness_status == "stale_after_child"
    assert summary.verifier_rerun_recommended is True
