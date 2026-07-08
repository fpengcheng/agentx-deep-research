from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from open_deep_research_app.db.app_db import get_connection, get_schema_version
from open_deep_research_app.db.migrations import downgrade_migrations, run_migrations


def test_migration_upgrade_creates_expected_tables(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert "workspaces" in names
    assert "workspace_settings_versions" in names
    assert "source_assets" in names
    assert "workspace_sources" in names
    assert "workspace_source_promotions" in names
    assert "research_run_sources" in names
    assert "research_candidate_sources" in names
    assert "ingestion_jobs" in names
    assert "ingestion_events" in names
    assert "conversations" in names
    assert "messages" in names
    assert "conversation_attachments" in names


def test_migration_sets_schema_version(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "app.db"
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    run_migrations(db_path)
    assert get_schema_version() in ("5", "6", "7", "8", "9", "10", "11", "12", "13", "14")


def test_source_lifecycle_revision_14_columns(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        run_source_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(research_run_sources)")
        }
        candidate_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(research_candidate_sources)")
        }
    assert {
        "verified",
        "verified_claim_ids_json",
        "verified_chunk_ids_json",
        "trust_score",
    }.issubset(run_source_columns)
    assert {"discovery_stage", "claim_id"}.issubset(candidate_columns)


def test_unique_constraints_for_settings_assets_and_jobs(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO workspaces (
                workspace_id, slug, title, description, status,
                active_settings_version_id, visibility, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "w1",
                "workspace-a",
                "Workspace A",
                None,
                "active",
                None,
                "private",
                "2025-01-01T00:00:00Z",
                "2025-01-01T00:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO workspace_settings_versions (
                settings_version_id, workspace_id, version, general_json,
                ingestion_policy_json, qa_policy_json, retrieval_policy_json,
                research_defaults_json, model_profile_id, storage_policy_json,
                created_at, activated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "s1",
                "w1",
                1,
                "{}",
                "{}",
                "{}",
                "{}",
                "{}",
                None,
                "{}",
                "2025-01-01T00:00:00Z",
                None,
            ),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO workspace_settings_versions (
                    settings_version_id, workspace_id, version, general_json,
                    ingestion_policy_json, qa_policy_json, retrieval_policy_json,
                    research_defaults_json, model_profile_id, storage_policy_json,
                    created_at, activated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "s2",
                    "w1",
                    1,
                    "{}",
                    "{}",
                    "{}",
                    "{}",
                    "{}",
                    None,
                    "{}",
                    "2025-01-01T00:00:00Z",
                    None,
                ),
            )

        conn.execute(
            """
            INSERT INTO source_assets (
                asset_id, source_type, content_hash, storage_key, mime_type,
                size_bytes, original_filename, canonical_url, acquired_at,
                metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "a1",
                "text",
                "hash1",
                "source-assets/a1/original",
                "text/plain",
                10,
                None,
                None,
                "2025-01-01T00:00:00Z",
                "{}",
                "2025-01-01T00:00:00Z",
            ),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO source_assets (
                    asset_id, source_type, content_hash, storage_key, mime_type,
                    size_bytes, original_filename, canonical_url, acquired_at,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "a2",
                    "text",
                    "hash1",
                    "source-assets/a2/original",
                    "text/plain",
                    10,
                    None,
                    None,
                    "2025-01-01T00:00:00Z",
                    "{}",
                    "2025-01-01T00:00:00Z",
                ),
            )

        conn.execute(
            """
            INSERT INTO workspace_sources (
                workspace_source_id, workspace_id, current_asset_id, title,
                source_type, source_locator_json, ingestion_status,
                business_status, document_id, chunk_count, error_code,
                error_message, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ws1",
                "w1",
                "a1",
                "Source",
                "text",
                "{}",
                "queued",
                "active",
                None,
                0,
                None,
                None,
                "2025-01-01T00:00:00Z",
                "2025-01-01T00:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO ingestion_jobs (
                ingestion_job_id, workspace_source_id, asset_id, status,
                current_stage, progress_current, progress_total, parser_version,
                chunker_version, embedding_profile_id, idempotency_key,
                error_code, error_message, created_at, started_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "j1",
                "ws1",
                "a1",
                "queued",
                "queued",
                0,
                0,
                "default",
                "default",
                "default",
                "key-1",
                None,
                None,
                "2025-01-01T00:00:00Z",
                None,
                None,
            ),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO ingestion_jobs (
                    ingestion_job_id, workspace_source_id, asset_id, status,
                    current_stage, progress_current, progress_total, parser_version,
                    chunker_version, embedding_profile_id, idempotency_key,
                    error_code, error_message, created_at, started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "j2",
                    "ws1",
                    "a1",
                    "queued",
                    "queued",
                    0,
                    0,
                    "default",
                    "default",
                    "default",
                    "key-1",
                    None,
                    None,
                    "2025-01-01T00:00:00Z",
                    None,
                    None,
                ),
            )


def test_foreign_key_constraints_reject_orphan_rows(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO workspace_settings_versions (
                    settings_version_id, workspace_id, version, general_json,
                    ingestion_policy_json, qa_policy_json, retrieval_policy_json,
                    research_defaults_json, model_profile_id, storage_policy_json,
                    created_at, activated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "s-orphan",
                    "missing-workspace",
                    1,
                    "{}",
                    "{}",
                    "{}",
                    "{}",
                    "{}",
                    None,
                    "{}",
                    "2025-01-01T00:00:00Z",
                    None,
                ),
            )

        conn.execute(
            """
            INSERT INTO workspaces (
                workspace_id, slug, title, description, status,
                active_settings_version_id, visibility, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "w-fk",
                "workspace-fk",
                "Workspace FK",
                None,
                "active",
                None,
                "private",
                "2025-01-01T00:00:00Z",
                "2025-01-01T00:00:00Z",
            ),
        )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO workspace_sources (
                    workspace_source_id, workspace_id, current_asset_id, title,
                    source_type, source_locator_json, ingestion_status,
                    business_status, document_id, chunk_count, error_code,
                    error_message, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "ws-orphan",
                    "w-fk",
                    "missing-asset",
                    "Broken Source",
                    "text",
                    "{}",
                    "pending",
                    "active",
                    None,
                    0,
                    None,
                    None,
                    "2025-01-01T00:00:00Z",
                    "2025-01-01T00:00:00Z",
                ),
            )


def test_migration_downgrade_removes_phase2_tables(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    downgrade_migrations("2", db_path)
    with get_connection(db_path) as conn:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert "workspaces" in names
    assert "workspace_settings_versions" in names
    assert "source_assets" not in names
    assert "workspace_sources" not in names
    assert "ingestion_jobs" not in names
    assert "ingestion_events" not in names
    assert "conversations" not in names
    assert "messages" not in names
    assert "conversation_attachments" not in names
