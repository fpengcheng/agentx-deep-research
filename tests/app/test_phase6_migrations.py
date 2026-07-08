"""Tests for revision 7 migration and Phase 6 tables."""

from __future__ import annotations

import sqlite3

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import MIGRATIONS, run_migrations


def _get_revision_7():
    for m in MIGRATIONS:
        if m.revision == "7":
            return m
    return None


def _setup_db(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    return db_path


def test_revision_7_exists():
    assert _get_revision_7() is not None, "Migration revision 7 must exist"


def _insert_workspace(conn, ws_id="w1", slug="w1"):
    conn.execute(
        f"INSERT OR IGNORE INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
        f"VALUES ('{ws_id}', '{slug}', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
    )
    conn.execute(
        f"INSERT OR IGNORE INTO workspace_settings_versions "
        f"(settings_version_id, workspace_id, version, general_json, ingestion_policy_json, "
        f"qa_policy_json, retrieval_policy_json, research_defaults_json, storage_policy_json, "
        f"created_at) "
        f"VALUES ('sv-1', '{ws_id}', 1, '{{}}', '{{}}', '{{}}', '{{}}', '{{}}', '{{}}', "
        f"'2026-01-01T00:00:00')"
    )


def _insert_snapshot_data(conn, snap_id, ws_id="w1"):
    conn.execute(
        f"INSERT OR IGNORE INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
        f"VALUES ('rp-{ws_id}', '{ws_id}', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
    )
    conn.execute(
        f"INSERT OR IGNORE INTO research_plan_versions "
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
        f"INSERT OR IGNORE INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
        f"VALUES ('cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
    )
    conn.execute(
        f"INSERT OR IGNORE INTO coverage_plan_versions "
        f"(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
        f"plan_version_id, version_number, status, content_hash, generation_method, "
        f"created_at, updated_at) "
        f"VALUES ('cv-{ws_id}', 'cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'pv-{ws_id}', "
        f"1, 'confirmed', 'def-{ws_id}', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
    )
    conn.execute(
        f"INSERT OR IGNORE INTO research_input_snapshots "
        f"(snapshot_id, schema_version, compiler_version, workspace_id, "
        f"research_plan_id, plan_version_id, plan_content_hash, "
        f"coverage_plan_id, coverage_version_id, coverage_content_hash, "
        f"settings_version_id, source_scope_json, research_brief_override, "
        f"coverage_plan_override_json, coverage_dependency_order_json, "
        f"compile_diagnostics_json, checksum, created_at) "
        f"VALUES ('{snap_id}', '1.0', 'v1', '{ws_id}', 'rp-{ws_id}', 'pv-{ws_id}', 'abc-{ws_id}', "
        f"'cp-{ws_id}', 'cv-{ws_id}', 'def-{ws_id}', 'sv-1', "
        f"'{{\"mode\":\"all_ready\",\"sources\":[]}}', 'brief', '{{}}', '[]', '[]', "
        f"'checksum-{snap_id}', '2026-01-01T00:00:00')"
    )


def _insert_research_run(conn, run_id="r1", ws_id="w1", snap_id="snap-1"):
    _insert_snapshot_data(conn, snap_id, ws_id)
    conn.execute(
        f"INSERT INTO research_runs (research_run_id, workspace_id, snapshot_id, status, "
        f"current_attempt_number, created_at, updated_at) "
        f"VALUES ('{run_id}', '{ws_id}', '{snap_id}', 'completed', 1, "
        f"'2026-01-01T00:00:00', '2026-01-01T00:00:00')"
    )
    conn.execute(
        f"INSERT INTO research_attempts (attempt_id, research_run_id, attempt_number, status, created_at) "
        f"VALUES ('a-{run_id}', '{run_id}', 1, 'completed', '2026-01-01T00:00:00')"
    )


def test_revision_7_creates_all_tables(tmp_path):
    db_path = _setup_db(tmp_path)

    expected_tables = [
        "research_run_relations",
        "research_snapshot_derivations",
        "report_versions",
        "report_version_sources",
        "report_version_artifacts",
        "report_followup_contexts",
        "verification_runs",
        "verification_findings",
    ]
    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    for tbl in expected_tables:
        assert tbl in tables, f"Table {tbl} must exist after revision 7"


def test_unique_constraints_relations_child_run(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        _insert_research_run(conn, "r2")
        conn.execute(
            "INSERT INTO research_run_relations (root_run_id, parent_run_id, child_run_id, relation_type, created_at) "
            "VALUES ('r1', 'r1', 'child-1', 'coverage_rerun', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO research_run_relations (root_run_id, parent_run_id, child_run_id, relation_type, created_at) "
                "VALUES ('r1', 'r1', 'child-1', 'task_rerun', '2026-01-01T00:00:00')"
            )


def test_unique_constraints_report_versions(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
            "created_at, updated_at) "
            "VALUES ('rv-1', 'w1', 'r1', 1, 'queued', 'checksum-a', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO report_versions "
                "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
                "created_at, updated_at) "
                "VALUES ('rv-2', 'w1', 'r1', 1, 'queued', 'checksum-b', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )


def test_unique_constraints_report_version_sources(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        _insert_research_run(conn, "r2")
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
            "created_at, updated_at) "
            "VALUES ('rv-1', 'w1', 'r1', 1, 'queued', 'checksum-a', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO report_version_sources "
            "(report_version_source_id, report_version_id, research_run_id, attempt_id, source_role, created_at) "
            "VALUES ('rvs-1', 'rv-1', 'r1', 'a-r1', 'root', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO report_version_sources "
                "(report_version_source_id, report_version_id, research_run_id, attempt_id, source_role, created_at) "
                "VALUES ('rvs-2', 'rv-1', 'r1', 'a-r2', 'coverage_rerun', '2026-01-01T00:00:00')"
            )


def test_unique_constraints_verification_runs(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
            "created_at, updated_at) "
            "VALUES ('rv-1', 'w1', 'r1', 1, 'completed', 'checksum-a', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO verification_runs "
            "(verification_run_id, workspace_id, report_version_id, status, verifier_mode, "
            "verifier_version, source_contract_version, input_checksum, "
            "created_at, updated_at) "
            "VALUES ('vr-1', 'w1', 'rv-1', 'queued', 'deterministic_lite', '1.0', '1.0', 'ic-abc', "
            "'2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO verification_runs "
                "(verification_run_id, workspace_id, report_version_id, status, verifier_mode, "
                "verifier_version, source_contract_version, input_checksum, "
                "created_at, updated_at) "
                "VALUES ('vr-2', 'w1', 'rv-1', 'queued', 'deterministic_lite', '1.0', '1.0', 'ic-abc', "
                "'2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )


def test_foreign_key_constraints_verification_findings(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO verification_findings "
                "(finding_id, verification_run_id, finding_type, severity, subject_type, subject_ref, message, "
                "confidence, created_at) "
                "VALUES ('f1', 'non-existent', 'weak_coverage', 'warning', 'coverage', 'ref', 'msg', "
                "0.3, '2026-01-01T00:00:00')"
            )


def test_cascade_delete_report_version_sources(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
            "created_at, updated_at) "
            "VALUES ('rv-1', 'w1', 'r1', 1, 'completed', 'checksum-a', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO report_version_sources "
            "(report_version_source_id, report_version_id, research_run_id, attempt_id, source_role, created_at) "
            "VALUES ('rvs-1', 'rv-1', 'r1', 'a-r1', 'root', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO report_version_artifacts "
            "(artifact_id, report_version_id, artifact_type, created_at) "
            "VALUES ('rva-1', 'rv-1', 'final_report', '2026-01-01T00:00:00')"
        )
        conn.commit()

        assert conn.execute("SELECT COUNT(*) FROM report_version_sources WHERE report_version_id = 'rv-1'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM report_version_artifacts WHERE report_version_id = 'rv-1'").fetchone()[0] == 1

        conn.execute("DELETE FROM report_versions WHERE report_version_id = 'rv-1'")
        conn.commit()

        assert conn.execute("SELECT COUNT(*) FROM report_version_sources WHERE report_version_id = 'rv-1'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM report_version_artifacts WHERE report_version_id = 'rv-1'").fetchone()[0] == 0


def test_cascade_delete_verification_findings(tmp_path):
    db_path = _setup_db(tmp_path)
    with get_connection(db_path) as conn:
        _insert_workspace(conn)
        _insert_research_run(conn, "r1")
        conn.execute(
            "INSERT INTO report_versions "
            "(report_version_id, workspace_id, root_run_id, version_number, status, source_set_checksum, "
            "created_at, updated_at) "
            "VALUES ('rv-1', 'w1', 'r1', 1, 'completed', 'checksum-a', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO verification_runs "
            "(verification_run_id, workspace_id, report_version_id, status, verifier_mode, "
            "verifier_version, source_contract_version, input_checksum, "
            "created_at, updated_at) "
            "VALUES ('vr-1', 'w1', 'rv-1', 'queued', 'deterministic_lite', '1.0', '1.0', 'ic-abc', "
            "'2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO verification_findings "
            "(finding_id, verification_run_id, finding_type, severity, subject_type, subject_ref, message, "
            "confidence, created_at) "
            "VALUES ('f1', 'vr-1', 'weak_coverage', 'warning', 'coverage', 'ref', 'msg', "
            "0.3, '2026-01-01T00:00:00')"
        )
        conn.commit()

        assert conn.execute("SELECT COUNT(*) FROM verification_findings WHERE verification_run_id = 'vr-1'").fetchone()[0] == 1

        conn.execute("DELETE FROM verification_runs WHERE verification_run_id = 'vr-1'")
        conn.commit()

        assert conn.execute("SELECT COUNT(*) FROM verification_findings WHERE verification_run_id = 'vr-1'").fetchone()[0] == 0


def test_repeat_migration_idempotent(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "research_run_relations" in tables
    assert "report_versions" in tables
    assert "verification_runs" in tables
    assert "verification_findings" in tables


def test_downgrade_revision_7(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    from open_deep_research_app.db.migrations import downgrade_migrations
    downgrade_migrations("6", db_path)

    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "research_run_relations" not in tables
    assert "research_snapshot_derivations" not in tables
    assert "report_versions" not in tables
    assert "report_version_sources" not in tables
    assert "report_version_artifacts" not in tables
    assert "report_followup_contexts" not in tables
    assert "verification_runs" not in tables
    assert "verification_findings" not in tables

    run_migrations(db_path)


def test_app_db_revision_7(tmp_path):
    db_path = tmp_path / "test_app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        version = conn.execute(
            "SELECT value FROM app_metadata WHERE key = 'schema_version'"
        ).fetchone()
    assert version is not None and version["value"] in ("9", "10", "11", "15", "16", "17", "18")
