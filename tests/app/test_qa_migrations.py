from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import downgrade_migrations, run_migrations
from open_deep_research_app.qa.domain.enums import QARunStatus
from open_deep_research_app.qa.domain.models import MessageCitationRecord, QARunRecord
from open_deep_research_app.qa.infrastructure.repositories import (
    MessageCitationRepository,
    QARunRepository,
)


def _seed_workspace_conversation_message_graph(conn: sqlite3.Connection) -> None:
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
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.execute(
        """
        INSERT INTO conversations (
            conversation_id, workspace_id, conversation_type, title,
            run_id, report_id, parent_conversation_id,
            forked_from_message_id, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "conv-1",
            "w1",
            "workspace_qa",
            "Conversation",
            None,
            None,
            None,
            None,
            "active",
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.execute(
        """
        INSERT INTO messages (
            message_id, conversation_id, role, content, citations_json,
            context_refs_json, model_metadata_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "msg-user",
            "conv-1",
            "user",
            "question",
            "[]",
            "[]",
            None,
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.execute(
        """
        INSERT INTO messages (
            message_id, conversation_id, role, content, citations_json,
            context_refs_json, model_metadata_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "msg-assistant",
            "conv-1",
            "assistant",
            "answer",
            "[]",
            "[]",
            None,
            "2026-01-01T00:00:01Z",
            "2026-01-01T00:00:01Z",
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
            "asset-1",
            "text",
            "hash-1",
            "source-assets/asset-1/original",
            "text/plain",
            10,
            None,
            None,
            "2026-01-01T00:00:00Z",
            "{}",
            "2026-01-01T00:00:00Z",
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
            "source-1",
            "w1",
            "asset-1",
            "Source",
            "text",
            "{}",
            "ready",
            "active",
            "doc-1",
            1,
            None,
            None,
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ),
    )


def test_revision4_creates_qa_tables(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert "qa_runs" in names
    assert "message_citations" in names


def test_revision4_downgrade_removes_qa_tables(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    downgrade_migrations("3", db_path)
    with get_connection(db_path) as conn:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert "qa_runs" not in names
    assert "message_citations" not in names


def test_qa_run_and_message_citation_repositories(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        _seed_workspace_conversation_message_graph(conn)
        conn.commit()

    qa_repo = QARunRepository(db_path)
    citation_repo = MessageCitationRepository(db_path)
    qa_run = QARunRecord(
        qa_run_id="qa-1",
        workspace_id="w1",
        conversation_id="conv-1",
        user_message_id="msg-user",
        status=QARunStatus.PENDING,
        original_query="question",
        retrieval_profile="hybrid_rrf",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )
    qa_repo.create(qa_run)

    stored = qa_repo.get("qa-1")
    assert stored is not None
    assert stored.status == QARunStatus.PENDING

    transitioned = qa_repo.transition(
        "qa-1",
        from_statuses={QARunStatus.PENDING},
        to_status=QARunStatus.SUCCEEDED,
        assistant_message_id="msg-assistant",
        updated_at="2026-01-01T00:00:01Z",
    )
    assert transitioned.status == QARunStatus.SUCCEEDED
    assert transitioned.assistant_message_id == "msg-assistant"

    citation_repo.create_many(
        [
            MessageCitationRecord(
                citation_id="cit-1",
                assistant_message_id="msg-assistant",
                citation_index=1,
                chunk_id="chunk-1",
                document_id="doc-1",
                workspace_source_id="source-1",
                source_title="Doc",
                source_type="pdf",
                source_url=None,
                page_num=1,
                section_title="Intro",
                text_snapshot="text",
                parent_chunk_id=None,
                created_at="2026-01-01T00:00:02Z",
            )
        ]
    )
    citations = citation_repo.list_by_message("msg-assistant")
    assert len(citations) == 1
    assert citations[0].chunk_id == "chunk-1"


def test_qa_run_user_message_uniqueness(tmp_path: Path):
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        _seed_workspace_conversation_message_graph(conn)
        conn.commit()
    qa_repo = QARunRepository(db_path)
    qa_repo.create(
        QARunRecord(
            qa_run_id="qa-1",
            workspace_id="w1",
            conversation_id="conv-1",
            user_message_id="msg-user",
            status=QARunStatus.PENDING,
            original_query="question",
            retrieval_profile="hybrid_rrf",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
    )
    with pytest.raises(sqlite3.IntegrityError):
        qa_repo.create(
            QARunRecord(
                qa_run_id="qa-2",
                workspace_id="w1",
                conversation_id="conv-1",
                user_message_id="msg-user",
                status=QARunStatus.PENDING,
                original_query="question 2",
                retrieval_profile="hybrid_rrf",
                created_at="2026-01-01T00:00:01Z",
                updated_at="2026-01-01T00:00:01Z",
            )
        )
