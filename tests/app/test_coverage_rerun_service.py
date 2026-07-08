"""Tests for targeted coverage rerun service."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.core.errors import AppError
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
from open_deep_research_app.research_progression.domain.models import (
    TargetedCoverageRequest,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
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
        research_brief_override="Test brief.",
        coverage_plan_override={},
        coverage_dependency_order=["k1"],
        compile_diagnostics=[],
        checksum="checksum-snap-1",
        created_at=_utc_now(),
    )
    snapshot_repo.create(snapshot)

    return db_path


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


def test_rerun_missing_coverage(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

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
            research_run_id="r1",
            target_coverage_ids=["cov-missing-1", "cov-missing-2"],
            reason="Missing coverage areas",
        )
    )

    assert result["child_run_id"] != "r1"
    assert len(result["target_coverage_ids"]) == 2
    assert result["child_snapshot_id"] is not None
    assert result["derivation_id"] is not None

    relation = relation_repo.get(result["child_run_id"])
    assert relation is not None
    assert relation.parent_run_id == "r1"
    assert relation.root_run_id == "r1"
    assert relation.relation_type.value == "coverage_rerun"

    derivation = derivation_repo.get(result["derivation_id"])
    assert derivation is not None
    assert derivation.parent_snapshot_id == "snap-1"


def test_rerun_weak_coverage(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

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
            research_run_id="r1",
            target_coverage_ids=["cov-weak-1"],
            reason="Weak evidence coverage",
        )
    )

    assert result["child_run_id"] is not None
    assert result["target_coverage_ids"] == ["cov-weak-1"]


def test_rerun_contradicted_coverage(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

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
            research_run_id="r1",
            target_coverage_ids=["cov-contradict-1"],
            reason="Contradictory evidence found",
        )
    )

    relation = relation_repo.get(result["child_run_id"])
    assert relation.rerun_reason == "Contradictory evidence found"


def test_reject_empty_coverage_ids(tmp_path):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        TargetedCoverageRequest(
            research_run_id="r1",
            target_coverage_ids=[],
        )


def test_reject_nonexistent_run(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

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

    with pytest.raises(AppError) as exc:
        service.create_coverage_rerun(
            TargetedCoverageRequest(
                research_run_id="non-existent",
                target_coverage_ids=["cov-1"],
            )
        )
    assert exc.value.status_code == 404


def test_child_run_independence_new_ids_differ_from_parent(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r-parent")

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
            research_run_id="r-parent",
            target_coverage_ids=["cov-1"],
        )
    )

    assert result["child_run_id"] != "r-parent"
    assert result["child_snapshot_id"] != "snap-1"

    child_run = run_repo.get(result["child_run_id"])
    assert child_run is not None
    assert child_run.research_run_id == result["child_run_id"]
    assert child_run.snapshot_id == result["child_snapshot_id"]
    assert child_run.status == ResearchRunStatus.queued
