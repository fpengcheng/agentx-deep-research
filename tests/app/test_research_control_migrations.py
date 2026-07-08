"""Tests for revision 5 migration and Phase 4 tables."""

from __future__ import annotations

import sqlite3

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import MIGRATIONS, run_migrations


def _get_revision_5_sql():
    for m in MIGRATIONS:
        if m.revision == "5":
            return m
    return None


def test_revision_5_exists():
    assert _get_revision_5_sql() is not None, "Migration revision 5 must exist"


def test_revision_5_creates_all_tables(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    expected_tables = [
        "research_plans",
        "research_plan_versions",
        "coverage_plans",
        "coverage_plan_versions",
        "coverage_items",
        "research_input_snapshots",
    ]
    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    for tbl in expected_tables:
        assert tbl in tables, f"Table {tbl} must exist after revision 5"


def test_research_plan_versions_unique_version(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) VALUES ('rp1', 'w1', 'Test Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions (plan_version_id, research_plan_id, workspace_id, version_number, status, content_json, content_hash, generation_method, created_at, updated_at) VALUES ('v1', 'rp1', 'w1', 1, 'draft', '{}', 'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO research_plan_versions (plan_version_id, research_plan_id, workspace_id, version_number, status, content_json, content_hash, generation_method, created_at, updated_at) VALUES ('v2', 'rp1', 'w1', 1, 'draft', '{}', 'xyz', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )


def test_single_plan_draft_constraint(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) VALUES ('rp1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions (plan_version_id, research_plan_id, workspace_id, version_number, status, content_json, content_hash, generation_method, created_at, updated_at) VALUES ('v1', 'rp1', 'w1', 1, 'draft', '{}', 'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO research_plan_versions (plan_version_id, research_plan_id, workspace_id, version_number, status, content_json, content_hash, generation_method, created_at, updated_at) VALUES ('v2', 'rp1', 'w1', 2, 'draft', '{}', 'xyz', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )


def test_coverage_items_cascade_delete(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) VALUES ('rp1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions (plan_version_id, research_plan_id, workspace_id, version_number, status, content_json, content_hash, generation_method, created_at, updated_at) VALUES ('pv1', 'rp1', 'w1', 1, 'confirmed', '{}', 'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) VALUES ('cp1', 'w1', 'rp1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions (coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, plan_version_id, version_number, status, content_hash, generation_method, created_at, updated_at) VALUES ('cv1', 'cp1', 'w1', 'rp1', 'pv1', 1, 'draft', 'xyz', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_items (coverage_item_id, coverage_version_id, item_key, title, description, category, priority, acceptance_criteria_json, required_source_families_json, minimum_evidence_count, dependencies_json, related_key_question_keys_json, display_order) VALUES ('ci1', 'cv1', 'k1', 'T1', 'D1', 'background', 'required', '[]', '[]', 1, '[]', '[]', 0)"
        )
        conn.commit()

        count = conn.execute(
            "SELECT COUNT(*) FROM coverage_items WHERE coverage_version_id = 'cv1'"
        ).fetchone()[0]
        assert count == 1

        conn.execute("DELETE FROM coverage_plan_versions WHERE coverage_version_id = 'cv1'")
        conn.commit()

        count = conn.execute("SELECT COUNT(*) FROM coverage_items WHERE coverage_item_id = 'ci1'").fetchone()[0]
        assert count == 0


def test_repeat_migration_is_idempotent(tmp_path):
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
    assert "research_plans" in tables
    assert "coverage_items" in tables
    assert "research_input_snapshots" in tables


def test_downgrade_revision_5(tmp_path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    from open_deep_research_app.db.migrations import downgrade_migrations
    downgrade_migrations("4", db_path)

    with get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "research_plans" not in tables
    assert "coverage_items" not in tables
    assert "research_input_snapshots" not in tables

    run_migrations(db_path)


def test_app_db_migration_5_placeholder(tmp_path):
    db_path = tmp_path / "test_app.db"
    run_migrations(db_path)
    from open_deep_research_app.db.app_db import get_connection
    with get_connection(db_path) as conn:
        version = conn.execute(
            "SELECT value FROM app_metadata WHERE key = 'schema_version'"
        ).fetchone()
    assert version is not None and version["value"] in ("5", "6", "7", "8", "9", "10", "11")
