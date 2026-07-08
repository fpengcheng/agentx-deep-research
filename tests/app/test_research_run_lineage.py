"""Tests for research run lineage — parent/child relation management."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_progression.application.lineage_service import (
    LineageService,
)
from open_deep_research_app.research_progression.domain.enums import (
    ResearchRunRelationType,
)
from open_deep_research_app.research_progression.domain.models import (
    ResearchRunRelation,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ResearchRunRelationRepository,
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
        conn.execute(
            "INSERT INTO research_input_snapshots "
            "(snapshot_id, schema_version, compiler_version, workspace_id, "
            "research_plan_id, plan_version_id, plan_content_hash, "
            "coverage_plan_id, coverage_version_id, coverage_content_hash, "
            "settings_version_id, source_scope_json, research_brief_override, "
            "coverage_plan_override_json, coverage_dependency_order_json, "
            "compile_diagnostics_json, checksum, created_at) "
            "VALUES ('snap-1', '1.0', 'v1', 'w1', 'rp-1', 'pv-1', 'abc', "
            "'cp-1', 'cv-1', 'def', 'sv-1', "
            "'{\"mode\":\"all_ready\",\"sources\":[]}', 'brief', '{}', '[]', '[]', "
            "'checksum-snap-1', '2026-01-01T00:00:00')"
        )
        conn.commit()

    return db_path


def _make_runs(repo: ResearchRunRepository, count: int, ws_id="w1", start_id="r") -> list[str]:
    ids = []
    now = _utc_now()
    for i in range(count):
        rid = f"{start_id}-{i + 1}"
        snap_id = "snap-1"
        run = ResearchRun(
            research_run_id=rid,
            workspace_id=ws_id,
            snapshot_id=snap_id,
            status=ResearchRunStatus.completed,
            current_attempt_number=1,
            created_at=now,
            updated_at=now,
        )
        repo.create(run)
        ids.append(rid)
    return ids


def test_create_root_to_child_relation(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 2)

    now = _utc_now()
    relation = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[1],
        relation_type=ResearchRunRelationType.coverage_rerun,
        target_coverage_ids_json='["cov-1","cov-2"]',
        rerun_reason="retry missing coverage",
        created_at=now,
    )
    saved = relation_repo.create(relation)
    assert saved.child_run_id == ids[1]
    assert saved.parent_run_id == ids[0]
    assert saved.root_run_id == ids[0]
    assert saved.relation_type == ResearchRunRelationType.coverage_rerun


def test_prevent_cycles_child_equals_parent(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 1)

    now = _utc_now()
    relation = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[0],
        relation_type=ResearchRunRelationType.coverage_rerun,
        created_at=now,
    )
    relation_repo.create(relation)

    second = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[0],
        relation_type=ResearchRunRelationType.task_rerun,
        created_at=now,
    )
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        relation_repo.create(second)


def test_child_can_only_have_one_parent(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 3)

    now = _utc_now()
    relation1 = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[1],
        relation_type=ResearchRunRelationType.coverage_rerun,
        created_at=now,
    )
    relation_repo.create(relation1)

    relation2 = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[2],
        child_run_id=ids[1],
        relation_type=ResearchRunRelationType.task_rerun,
        created_at=now,
    )
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        relation_repo.create(relation2)


def test_get_parent_returns_correct_relation(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 2)

    now = _utc_now()
    relation = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[1],
        relation_type=ResearchRunRelationType.coverage_rerun,
        target_coverage_ids_json='["cov-1"]',
        created_at=now,
    )
    relation_repo.create(relation)

    parent = relation_repo.get_parent(ids[1])
    assert parent is not None
    assert parent.child_run_id == ids[1]
    assert parent.parent_run_id == ids[0]

    nonexistent = relation_repo.get_parent("non-existent")
    assert nonexistent is None


def test_lineage_depth_check(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 4)

    now = _utc_now()
    relations = [
        ResearchRunRelation(
            root_run_id=ids[0],
            parent_run_id=ids[0],
            child_run_id=ids[1],
            relation_type=ResearchRunRelationType.coverage_rerun,
            created_at=now,
        ),
        ResearchRunRelation(
            root_run_id=ids[0],
            parent_run_id=ids[1],
            child_run_id=ids[2],
            relation_type=ResearchRunRelationType.task_rerun,
            created_at=now,
        ),
        ResearchRunRelation(
            root_run_id=ids[0],
            parent_run_id=ids[2],
            child_run_id=ids[3],
            relation_type=ResearchRunRelationType.coverage_rerun,
            created_at=now,
        ),
    ]
    for rel in relations:
        relation_repo.create(rel)

    service = LineageService(relation_repo=relation_repo, run_repo=run_repo)

    lineage = service.get_lineage(ids[1])
    assert lineage.root_run_id == ids[0]
    assert len(lineage.child_run_ids) >= 1

    deep = service.get_lineage(ids[3])
    assert deep.root_run_id == ids[0]
    assert deep.parent_run_id == ids[2]


def test_lineage_retrieval_root_and_children(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 3)

    now = _utc_now()
    rel1 = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[1],
        relation_type=ResearchRunRelationType.coverage_rerun,
        created_at=now,
    )
    rel2 = ResearchRunRelation(
        root_run_id=ids[0],
        parent_run_id=ids[0],
        child_run_id=ids[2],
        relation_type=ResearchRunRelationType.task_rerun,
        created_at=now,
    )
    relation_repo.create(rel1)
    relation_repo.create(rel2)

    all_relations = relation_repo.get_by_root(ids[0])
    assert len(all_relations) == 2

    children = relation_repo.get_children(ids[0])
    assert len(children) == 2
    child_ids = {c.child_run_id for c in children}
    assert child_ids == {ids[1], ids[2]}


def test_get_lineage_nonexistent_run(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    service = LineageService(relation_repo=relation_repo, run_repo=run_repo)

    from open_deep_research_app.core.errors import AppError
    with pytest.raises(AppError) as exc:
        service.get_lineage("non-existent")
    assert exc.value.status_code == 404


def test_get_lineage_without_relation(tmp_path):
    db_path = _setup_db(tmp_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    run_repo = ResearchRunRepository(db_path)

    ids = _make_runs(run_repo, 1)

    service = LineageService(relation_repo=relation_repo, run_repo=run_repo)

    from open_deep_research_app.core.errors import AppError
    with pytest.raises(AppError) as exc:
        service.get_lineage(ids[0])
    assert exc.value.status_code == 404
