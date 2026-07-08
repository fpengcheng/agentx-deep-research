"""Tests for Phase 6 workspace isolation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.models import (
    ResearchInputSnapshot,
    SourceScopeSnapshot,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_progression.application.child_snapshot_compiler import (
    ChildSnapshotCompiler,
)
from open_deep_research_app.research_progression.application.targeted_rerun_service import (
    TargetedRerunService,
)
from open_deep_research_app.research_progression.domain.enums import (
    ReportVersionStatus,
    ResearchRunRelationType,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportVersion,
    ResearchRunRelation,
    TargetedCoverageRequest,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ReportVersionRepository,
    ResearchRunRelationRepository,
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.domain.enums import ResearchRunStatus
from open_deep_research_app.research_runs.domain.models import ResearchRun
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db_multi_workspace(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        for ws_id in ("ws-A", "ws-B"):
            conn.execute(
                f"INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
                f"VALUES ('{ws_id}', '{ws_id}', 'Workspace {ws_id}', 'active', "
                f"'2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                f"INSERT INTO workspace_settings_versions "
                f"(settings_version_id, workspace_id, version, general_json, ingestion_policy_json, "
                f"qa_policy_json, retrieval_policy_json, research_defaults_json, storage_policy_json, "
                f"created_at) "
                f"VALUES ('sv-{ws_id}', '{ws_id}', 1, '{{}}', '{{}}', '{{}}', '{{}}', '{{}}', '{{}}', "
                f"'2026-01-01T00:00:00')"
            )
            conn.execute(
                f"INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
                f"VALUES ('rp-{ws_id}', '{ws_id}', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                f"INSERT INTO research_plan_versions "
                f"(plan_version_id, research_plan_id, workspace_id, version_number, status, "
                f"content_json, content_hash, generation_method, created_at, updated_at) "
                f"VALUES ('pv-{ws_id}', 'rp-{ws_id}', '{ws_id}', 1, 'confirmed', "
                f"'{{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
                f"\"scope\":{{\"depth\":\"standard\"}},\"key_questions\":[{{\"key\":\"k1\","
                f"\"question\":\"Q1?\",\"priority\":\"required\"}}],"
                f"\"constraints\":{{}},\"source_policy\":{{}},\"output_requirements\":{{}},"
                f"\"assumptions\":[],\"clarifications\":[]}}', "
                f"'abc-{ws_id}', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                f"INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
                f"VALUES ('cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                f"INSERT INTO coverage_plan_versions "
                f"(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
                f"plan_version_id, version_number, status, content_hash, generation_method, "
                f"created_at, updated_at) "
                f"VALUES ('cv-{ws_id}', 'cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'pv-{ws_id}', "
                f"1, 'confirmed', 'def-{ws_id}', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
        conn.commit()

    snapshot_repo = SnapshotRepository(db_path)
    for ws_id in ("ws-A", "ws-B"):
        snapshot = ResearchInputSnapshot(
            snapshot_id=f"snap-{ws_id}",
            schema_version="1.0",
            compiler_version="v1",
            workspace_id=ws_id,
            research_plan_id=f"rp-{ws_id}",
            plan_version_id=f"pv-{ws_id}",
            plan_content_hash=f"abc-{ws_id}",
            coverage_plan_id=f"cp-{ws_id}",
            coverage_version_id=f"cv-{ws_id}",
            coverage_content_hash=f"def-{ws_id}",
            settings_version_id=f"sv-{ws_id}",
            source_scope=SourceScopeSnapshot(mode="all_ready", sources=[]),
            research_brief_override="Test brief.",
            coverage_plan_override={},
            coverage_dependency_order=["k1"],
            compile_diagnostics=[],
            checksum=f"checksum-{ws_id}",
            created_at=_utc_now(),
        )
        snapshot_repo.create(snapshot)

    return db_path


def _make_run(repo: ResearchRunRepository, run_id: str, ws_id: str) -> ResearchRun:
    now = _utc_now()
    run = ResearchRun(
        research_run_id=run_id,
        workspace_id=ws_id,
        snapshot_id=f"snap-{ws_id}",
        status=ResearchRunStatus.completed,
        current_attempt_number=1,
        created_at=now,
        updated_at=now,
    )
    repo.create(run)
    return run


def test_cross_workspace_lineage_links_within_same_root(tmp_path):
    db_path = _setup_db_multi_workspace(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    _make_run(run_repo, "r-A1", "ws-A")
    _make_run(run_repo, "r-A2", "ws-A")
    _make_run(run_repo, "r-B1", "ws-B")

    now = _utc_now()
    rel = ResearchRunRelation(
        root_run_id="r-A1",
        parent_run_id="r-A1",
        child_run_id="r-A2",
        relation_type=ResearchRunRelationType.coverage_rerun,
        target_coverage_ids_json='["cov-1"]',
        created_at=now,
    )
    relation_repo.create(rel)

    parent = relation_repo.get_parent("r-A2")
    assert parent is not None
    assert parent.root_run_id == "r-A1"

    children = relation_repo.get_children("r-A1")
    assert len(children) == 1
    assert children[0].child_run_id == "r-A2"

    cross_ws_children = relation_repo.get_children("r-B1")
    assert len(cross_ws_children) == 0


def test_cross_workspace_snapshot_derivation_scoped_to_source(tmp_path):
    db_path = _setup_db_multi_workspace(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r-A1", "ws-A")
    _make_run(run_repo, "r-B1", "ws-B")

    derivs_A = derivation_repo.list_by_source_run("r-A1")
    assert len(derivs_A) == 0

    derivs_B = derivation_repo.list_by_source_run("r-B1")
    assert len(derivs_B) == 0


def test_cross_workspace_report_version_scoped_to_workspace(tmp_path):
    db_path = _setup_db_multi_workspace(tmp_path)
    rv_repo = ReportVersionRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    _make_run(run_repo, "r-A1", "ws-A")
    _make_run(run_repo, "r-B1", "ws-B")

    now = _utc_now()
    rv_A = ReportVersion(
        report_version_id="rv-A",
        workspace_id="ws-A",
        root_run_id="r-A1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-A",
        created_at=now,
        updated_at=now,
    )
    rv_repo.create(rv_A)

    rv_B = ReportVersion(
        report_version_id="rv-B",
        workspace_id="ws-B",
        root_run_id="r-B1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-B",
        created_at=now,
        updated_at=now,
    )
    rv_repo.create(rv_B)

    fetched_A = rv_repo.get("rv-A")
    assert fetched_A.workspace_id == "ws-A"

    fetched_B = rv_repo.get("rv-B")
    assert fetched_B.workspace_id == "ws-B"

    assert fetched_A.workspace_id != fetched_B.workspace_id


def test_cross_workspace_rerun_links_root_workspace(tmp_path, monkeypatch):
    db_path = _setup_db_multi_workspace(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r-A1", "ws-A")
    _make_run(run_repo, "r-B1", "ws-B")

    service = TargetedRerunService(
        run_repo=run_repo,
        relation_repo=relation_repo,
        derivation_repo=derivation_repo,
        attempt_repo=ResearchAttemptRepository(db_path),
        event_repo=ResearchEventRepository(db_path),
        snapshot_compiler=ChildSnapshotCompiler(
            run_repo=run_repo,
            snapshot_repo=snapshot_repo,
            derivation_repo=derivation_repo,
        ),
    )

    result = service.create_coverage_rerun(
        TargetedCoverageRequest(
            research_run_id="r-A1",
            target_coverage_ids=["cov-x"],
        )
    )

    relation = relation_repo.get(result["child_run_id"])
    assert relation.root_run_id == "r-A1"
    assert relation.parent_run_id == "r-A1"

    derivation = derivation_repo.get(result["derivation_id"])
    assert derivation.source_run_id == "r-A1"
