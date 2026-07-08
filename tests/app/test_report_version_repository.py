"""Tests for report version repository operations."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_progression.domain.enums import (
    ReportVersionStatus,
    SourceRole,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportVersion,
    ReportVersionSource,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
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
        conn.execute(
            "INSERT INTO research_runs (research_run_id, workspace_id, snapshot_id, status, "
            "current_attempt_number, created_at, updated_at) "
            "VALUES ('r1', 'w1', 'snap-1', 'completed', 1, '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_attempts (attempt_id, research_run_id, attempt_number, status, created_at) "
            "VALUES ('a-r1', 'r1', 1, 'completed', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_runs (research_run_id, workspace_id, snapshot_id, status, "
            "current_attempt_number, created_at, updated_at) "
            "VALUES ('r2', 'w1', 'snap-1', 'completed', 1, '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_attempts (attempt_id, research_run_id, attempt_number, status, created_at) "
            "VALUES ('a-r2', 'r2', 1, 'completed', '2026-01-01T00:00:00')"
        )
        conn.commit()

    return db_path


def test_create_version(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ReportVersionRepository(db_path)

    now = _utc_now()
    rv = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-abc",
        created_at=now,
        updated_at=now,
    )
    saved = repo.create(rv)

    assert saved.report_version_id == "rv-1"
    assert saved.workspace_id == "w1"
    assert saved.root_run_id == "r1"
    assert saved.version_number == 1
    assert saved.status == ReportVersionStatus.queued
    assert saved.source_set_checksum == "checksum-abc"


def test_list_by_root_run(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ReportVersionRepository(db_path)

    now = _utc_now()
    rv1 = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-a",
        created_at=now,
        updated_at=now,
    )
    rv2 = ReportVersion(
        report_version_id="rv-2",
        workspace_id="w1",
        root_run_id="r1",
        version_number=2,
        status=ReportVersionStatus.completed,
        source_set_checksum="checksum-b",
        created_at=now,
        updated_at=now,
    )
    rv3 = ReportVersion(
        report_version_id="rv-3",
        workspace_id="w1",
        root_run_id="r2",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-c",
        created_at=now,
        updated_at=now,
    )

    repo.create(rv1)
    repo.create(rv2)
    repo.create(rv3)

    versions_r1 = repo.list_by_root_run("r1")
    assert len(versions_r1) == 2
    assert versions_r1[0].version_number >= versions_r1[1].version_number

    versions_r2 = repo.list_by_root_run("r2")
    assert len(versions_r2) == 1
    assert versions_r2[0].report_version_id == "rv-3"


def test_unique_version_number_per_root_run(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ReportVersionRepository(db_path)

    now = _utc_now()
    rv1 = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-a",
        created_at=now,
        updated_at=now,
    )
    repo.create(rv1)

    rv_dup = ReportVersion(
        report_version_id="rv-dup",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-dup",
        created_at=now,
        updated_at=now,
    )
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create(rv_dup)


def test_unique_source_set_checksum_per_root_run(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ReportVersionRepository(db_path)

    now = _utc_now()
    rv1 = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-abc",
        created_at=now,
        updated_at=now,
    )
    repo.create(rv1)

    rv_same_checksum = ReportVersion(
        report_version_id="rv-2",
        workspace_id="w1",
        root_run_id="r1",
        version_number=2,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-abc",
        created_at=now,
        updated_at=now,
    )
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create(rv_same_checksum)


def test_version_source_management(tmp_path):
    db_path = _setup_db(tmp_path)
    rv_repo = ReportVersionRepository(db_path)
    rv_source_repo = ReportVersionSourceRepository(db_path)

    now = _utc_now()
    rv = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-abc",
        created_at=now,
        updated_at=now,
    )
    rv_repo.create(rv)

    src1 = ReportVersionSource(
        report_version_source_id="rvs-1",
        report_version_id="rv-1",
        research_run_id="r1",
        attempt_id="a-r1",
        source_role=SourceRole.root,
        selection_order=0,
        created_at=now,
    )
    src2 = ReportVersionSource(
        report_version_source_id="rvs-2",
        report_version_id="rv-1",
        research_run_id="r2",
        attempt_id="a-r2",
        source_role=SourceRole.coverage_rerun,
        selection_order=1,
        created_at=now,
    )
    rv_source_repo.create(src1)
    rv_source_repo.create(src2)

    sources = rv_source_repo.list_by_report_version("rv-1")
    assert len(sources) == 2
    assert sources[0].selection_order == 0
    assert sources[1].selection_order == 1

    src_retrieved = rv_source_repo.get("rvs-1")
    assert src_retrieved is not None
    assert src_retrieved.research_run_id == "r1"
    assert src_retrieved.source_role == SourceRole.root


def test_get_latest(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ReportVersionRepository(db_path)

    now = _utc_now()
    rv1 = ReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.completed,
        source_set_checksum="checksum-a",
        created_at=now,
        updated_at=now,
    )
    rv2 = ReportVersion(
        report_version_id="rv-2",
        workspace_id="w1",
        root_run_id="r1",
        version_number=2,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-b",
        created_at=now,
        updated_at=now,
    )
    repo.create(rv1)
    repo.create(rv2)

    latest = repo.get_latest("r1")
    assert latest is not None
    assert latest.report_version_id == "rv-2"
    assert latest.version_number == 2

    nonexistent = repo.get_latest("non-existent")
    assert nonexistent is None
