"""Tests for child snapshot compilation — deterministic derivation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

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
from open_deep_research_app.research_progression.domain.enums import (
    SnapshotDerivationType,
)
from open_deep_research_app.research_progression.domain.models import (
    SnapshotDerivation,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.domain.enums import ResearchRunStatus
from open_deep_research_app.research_runs.domain.models import ResearchRun
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspace_settings_versions "
            "(settings_version_id, workspace_id, version, general_json, ingestion_policy_json, "
            "qa_policy_json, retrieval_policy_json, research_defaults_json, storage_policy_json, "
            "created_at) "
            "VALUES ('sv-1', 'w1', 1, '{}', '{}', '{}', '{}', '{}', '{}', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-1', 'w1', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
            "content_json, content_hash, generation_method, created_at, updated_at) "
            "VALUES ('pv-1', 'rp-1', 'w1', 1, 'confirmed', "
            "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
            "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
            "\"question\":\"Q1?\",\"priority\":\"required\"}],"
            "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
            "\"assumptions\":[],\"clarifications\":[]}', "
            "'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-1', 'w1', 'rp-1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at) "
            "VALUES ('cv-1', 'cp-1', 'w1', 'rp-1', 'pv-1', 1, 'confirmed', "
            "'def', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    snapshot_repo = SnapshotRepository(db_path)
    snapshot = ResearchInputSnapshot(
        snapshot_id="snap-1",
        schema_version="1.0",
        compiler_version="v1",
        workspace_id="w1",
        research_plan_id="rp-1",
        plan_version_id="pv-1",
        plan_content_hash="abc",
        coverage_plan_id="cp-1",
        coverage_version_id="cv-1",
        coverage_content_hash="def",
        settings_version_id="sv-1",
        source_scope=SourceScopeSnapshot(mode="all_ready", sources=[]),
        research_brief_override="Parent research brief.",
        coverage_plan_override={},
        coverage_dependency_order=["k1"],
        compile_diagnostics=[],
        checksum="checksum-snap-1",
        created_at=_utc_now(),
    )
    snapshot_repo.create(snapshot)

    return db_path, snapshot_repo


def _make_run(repo: ResearchRunRepository, run_id="r1", ws_id="w1"):
    now = _utc_now()
    run = ResearchRun(
        research_run_id=run_id,
        workspace_id=ws_id,
        snapshot_id="snap-1",
        status=ResearchRunStatus.completed,
        current_attempt_number=1,
        created_at=now,
        updated_at=now,
    )
    repo.create(run)
    return run


def test_deterministic_child_snapshot_compilation_for_coverage(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

    now = _utc_now()
    derivation = SnapshotDerivation(
        derivation_id="deriv-1",
        source_run_id="r1",
        parent_snapshot_id="snap-1",
        child_snapshot_id="child-snap-1",
        derivation_type=SnapshotDerivationType.targeted_coverage,
        target_coverage_ids_json='["k1"]',
        included_coverage_ids_json='["k1"]',
        dependency_closure_json='["k1"]',
        created_at=now,
    )
    derivation_repo.create(derivation)

    compiler = ChildSnapshotCompiler(
        run_repo=run_repo,
        snapshot_repo=snapshot_repo,
        derivation_repo=derivation_repo,
    )
    result = compiler.compile_child_snapshot("deriv-1")

    assert result["child_snapshot_id"] == "child-snap-1"
    assert result["derivation_type"] == "targeted_coverage"
    assert result["source_run_id"] == "r1"
    assert result["workspace_id"] == "w1"
    assert "parent_snapshot_ref" in result
    assert "overrides" in result
    assert "target_coverage_ids" in result["overrides"]
    assert result["overrides"]["target_coverage_ids"] == ["k1"]


def test_compile_for_task_rerun(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

    now = _utc_now()
    derivation = SnapshotDerivation(
        derivation_id="deriv-2",
        source_run_id="r1",
        parent_snapshot_id="snap-1",
        child_snapshot_id="child-snap-2",
        derivation_type=SnapshotDerivationType.targeted_task,
        source_task_ids_json='["task-1","task-2"]',
        created_at=now,
    )
    derivation_repo.create(derivation)

    compiler = ChildSnapshotCompiler(
        run_repo=run_repo,
        snapshot_repo=snapshot_repo,
        derivation_repo=derivation_repo,
    )
    result = compiler.compile_child_snapshot("deriv-2")

    assert result["child_snapshot_id"] == "child-snap-2"
    assert result["derivation_type"] == "targeted_task"
    assert "source_task_ids" in result["overrides"]
    assert result["overrides"]["source_task_ids"] == ["task-1", "task-2"]


def test_compile_nonexistent_derivation(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    compiler = ChildSnapshotCompiler(
        run_repo=run_repo,
        snapshot_repo=snapshot_repo,
        derivation_repo=derivation_repo,
    )
    from open_deep_research_app.core.errors import AppError
    with pytest.raises(AppError) as exc:
        compiler.compile_child_snapshot("non-existent")
    assert exc.value.status_code == 404


def test_compile_nonexistent_source_run(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    now = _utc_now()
    derivation = SnapshotDerivation(
        derivation_id="deriv-3",
        source_run_id="nonexistent-run",
        parent_snapshot_id="snap-1",
        child_snapshot_id="child-snap-3",
        derivation_type=SnapshotDerivationType.targeted_coverage,
        target_coverage_ids_json='["k1"]',
        created_at=now,
    )
    derivation_repo.create(derivation)

    compiler = ChildSnapshotCompiler(
        run_repo=run_repo,
        snapshot_repo=snapshot_repo,
        derivation_repo=derivation_repo,
    )
    from open_deep_research_app.core.errors import AppError
    with pytest.raises(AppError) as exc:
        compiler.compile_child_snapshot("deriv-3")
    assert exc.value.status_code == 404


def test_coverage_dependency_closure_preserved(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

    now = _utc_now()
    derivation = SnapshotDerivation(
        derivation_id="deriv-4",
        source_run_id="r1",
        parent_snapshot_id="snap-1",
        child_snapshot_id="child-snap-4",
        derivation_type=SnapshotDerivationType.targeted_coverage,
        target_coverage_ids_json='["A"]',
        included_coverage_ids_json='["A","B","C"]',
        dependency_closure_json='["B","C"]',
        created_at=now,
    )
    saved = derivation_repo.create(derivation)

    deps = json.loads(saved.dependency_closure_json)
    assert deps == ["B", "C"]

    included = json.loads(saved.included_coverage_ids_json)
    assert "A" in included
    assert "B" in included


def test_targeted_brief_preserved_in_overrides(tmp_path):
    db_path, snapshot_repo = _setup_db(tmp_path)
    run_repo = ResearchRunRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

    now = _utc_now()
    derivation = SnapshotDerivation(
        derivation_id="deriv-5",
        source_run_id="r1",
        parent_snapshot_id="snap-1",
        child_snapshot_id="child-snap-5",
        derivation_type=SnapshotDerivationType.targeted_coverage,
        target_coverage_ids_json='["k1"]',
        parent_state_summary_json='{"status":"completed"}',
        created_at=now,
    )
    derivation_repo.create(derivation)

    compiler = ChildSnapshotCompiler(
        run_repo=run_repo,
        snapshot_repo=snapshot_repo,
        derivation_repo=derivation_repo,
    )
    result = compiler.compile_child_snapshot("deriv-5")

    assert result["workspace_id"] == "w1"
    assert result["source_run_id"] == "r1"
    assert result["overrides"]["derivation_type"] == "targeted_coverage"
