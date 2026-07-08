"""SQLite repositories for workspace product entities."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_load(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


class WorkspaceRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        workspace_id: str,
        slug: str,
        title: str,
        description: str | None,
        status: str,
        active_settings_version_id: str,
        visibility: str,
        protected_at: str | None,
        archived_at: str | None,
        deleted_at: str | None,
        created_at: str,
        updated_at: str,
        owner_user_id: str | None = None,
        organization_id: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO workspaces (
                    workspace_id, slug, title, description, status,
                    active_settings_version_id, owner_user_id, organization_id,
                    visibility, protected_at, archived_at, deleted_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workspace_id,
                    slug,
                    title,
                    description,
                    status,
                    active_settings_version_id,
                    owner_user_id,
                    organization_id,
                    visibility,
                    protected_at,
                    archived_at,
                    deleted_at,
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(workspace_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def get_by_slug(
        self, slug: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM workspaces WHERE slug = ?",
                (slug,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_all(self, *, conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                "SELECT * FROM workspaces ORDER BY updated_at DESC, workspace_id DESC"
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def update_fields(
        self,
        workspace_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            values = list(fields.values()) + [workspace_id]
            connection.execute(
                f"UPDATE workspaces SET {assignments} WHERE workspace_id = ?",
                values,
            )
            if managed:
                connection.commit()
            row = self.get_by_id(workspace_id, conn=connection)
            assert row is not None
            return row
        finally:
            if managed:
                connection.close()


class WorkspaceSettingsVersionRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        settings_version_id: str,
        workspace_id: str,
        version: int,
        settings: WorkspaceSettingsPayload,
        created_at: str,
        activated_at: str | None,
        model_profile_id: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        payload = settings.model_dump(mode="json")
        try:
            connection.execute(
                """
                INSERT INTO workspace_settings_versions (
                    settings_version_id, workspace_id, version,
                    general_json, ingestion_policy_json, qa_policy_json,
                    retrieval_policy_json, research_defaults_json,
                    model_profile_id, storage_policy_json,
                    created_at, activated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    settings_version_id,
                    workspace_id,
                    version,
                    _json_dump(payload["general"]),
                    _json_dump(payload["ingestion_policy"]),
                    _json_dump(payload["qa_policy"]),
                    _json_dump(payload["retrieval_policy"]),
                    _json_dump(payload["research_defaults"]),
                    model_profile_id,
                    _json_dump(payload["storage_policy"]),
                    created_at,
                    activated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(settings_version_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, settings_version_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM workspace_settings_versions WHERE settings_version_id = ?",
                (settings_version_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_workspace(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM workspace_settings_versions
                WHERE workspace_id = ?
                ORDER BY version DESC
                """,
                (workspace_id,),
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def get_active_for_workspace(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                """
                SELECT s.*
                FROM workspace_settings_versions s
                JOIN workspaces w
                  ON w.active_settings_version_id = s.settings_version_id
                WHERE w.workspace_id = ?
                """,
                (workspace_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def get_next_version(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> int:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                """
                SELECT COALESCE(MAX(version), 0) AS max_version
                FROM workspace_settings_versions
                WHERE workspace_id = ?
                """,
                (workspace_id,),
            ).fetchone()
            max_version = int(row["max_version"]) if row else 0
            return max_version + 1
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["settings"] = {
            "general": _json_load(payload.pop("general_json"), {}),
            "ingestion_policy": _json_load(payload.pop("ingestion_policy_json"), {}),
            "qa_policy": _json_load(payload.pop("qa_policy_json"), {}),
            "retrieval_policy": _json_load(payload.pop("retrieval_policy_json"), {}),
            "research_defaults": _json_load(
                payload.pop("research_defaults_json"), {}
            ),
            "storage_policy": _json_load(payload.pop("storage_policy_json"), {}),
        }
        return payload


class SourceAssetRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        asset_id: str,
        source_type: str,
        content_hash: str,
        storage_key: str,
        mime_type: str | None,
        size_bytes: int | None,
        original_filename: str | None,
        canonical_url: str | None,
        acquired_at: str,
        metadata: dict[str, Any],
        created_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO source_assets (
                    asset_id, source_type, content_hash, storage_key, mime_type,
                    size_bytes, original_filename, canonical_url, acquired_at,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    source_type,
                    content_hash,
                    storage_key,
                    mime_type,
                    size_bytes,
                    original_filename,
                    canonical_url,
                    acquired_at,
                    _json_dump(metadata),
                    created_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(asset_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, asset_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM source_assets WHERE asset_id = ?",
                (asset_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def get_by_content_hash(
        self, content_hash: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM source_assets WHERE content_hash = ?",
                (content_hash,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["metadata"] = _json_load(payload.pop("metadata_json"), {})
        return payload


class WorkspaceSourceRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        workspace_source_id: str,
        workspace_id: str,
        current_asset_id: str | None,
        title: str,
        source_type: str,
        source_locator: dict[str, Any],
        ingestion_status: str,
        business_status: str,
        document_id: str | None,
        chunk_count: int,
        error_code: str | None,
        error_message: str | None,
        created_at: str,
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO workspace_sources (
                    workspace_source_id, workspace_id, current_asset_id, title,
                    source_type, source_locator_json, ingestion_status,
                    business_status, document_id, chunk_count, error_code,
                    error_message, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workspace_source_id,
                    workspace_id,
                    current_asset_id,
                    title,
                    source_type,
                    _json_dump(source_locator),
                    ingestion_status,
                    business_status,
                    document_id,
                    chunk_count,
                    error_code,
                    error_message,
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(workspace_source_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, workspace_source_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM workspace_sources WHERE workspace_source_id = ?",
                (workspace_source_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_workspace(
        self,
        workspace_id: str,
        *,
        include_deleted: bool = False,
        conn: sqlite3.Connection | None = None,
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            query = """
                SELECT * FROM workspace_sources
                WHERE workspace_id = ?
            """
            params: list[Any] = [workspace_id]
            if not include_deleted:
                query += " AND business_status != ?"
                params.append("deleted")
            query += " ORDER BY created_at DESC"
            rows = connection.execute(query, tuple(params)).fetchall()
            return [self._row_to_dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def update_fields(
        self,
        workspace_source_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        normalized = dict(fields)
        if "source_locator" in normalized:
            normalized["source_locator_json"] = _json_dump(normalized.pop("source_locator"))
        try:
            assignments = ", ".join(f"{key} = ?" for key in normalized)
            values = list(normalized.values()) + [workspace_source_id]
            connection.execute(
                f"UPDATE workspace_sources SET {assignments} WHERE workspace_source_id = ?",
                values,
            )
            if managed:
                connection.commit()
            row = self.get_by_id(workspace_source_id, conn=connection)
            assert row is not None
            return row
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["source_locator"] = _json_load(
            payload.pop("source_locator_json"),
            {},
        )
        return payload


class WorkspaceSourcePromotionRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def upsert(
        self,
        *,
        workspace_source_promotion_id: str,
        workspace_id: str,
        workspace_source_id: str,
        research_run_id: str,
        run_source_id: str,
        promoted_from_document_id: str | None,
        source_url: str | None,
        canonical_url: str | None,
        source_origin: str | None,
        source_family: str | None,
        promotion_mode: str,
        promotion_status: str,
        reason: str | None,
        citation_count: int,
        evidence_count: int,
        task_ids: list[str],
        coverage_ids: list[str],
        metadata: dict[str, Any],
        created_at: str,
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO workspace_source_promotions (
                    workspace_source_promotion_id, workspace_id, workspace_source_id,
                    research_run_id, run_source_id, promoted_from_document_id,
                    source_url, canonical_url, source_origin, source_family,
                    promotion_mode, promotion_status, reason, citation_count,
                    evidence_count, task_ids_json, coverage_ids_json,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, research_run_id, run_source_id)
                DO UPDATE SET
                    workspace_source_id = excluded.workspace_source_id,
                    promoted_from_document_id = excluded.promoted_from_document_id,
                    source_url = excluded.source_url,
                    canonical_url = excluded.canonical_url,
                    source_origin = excluded.source_origin,
                    source_family = excluded.source_family,
                    promotion_mode = excluded.promotion_mode,
                    promotion_status = excluded.promotion_status,
                    reason = excluded.reason,
                    citation_count = excluded.citation_count,
                    evidence_count = excluded.evidence_count,
                    task_ids_json = excluded.task_ids_json,
                    coverage_ids_json = excluded.coverage_ids_json,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    workspace_source_promotion_id,
                    workspace_id,
                    workspace_source_id,
                    research_run_id,
                    run_source_id,
                    promoted_from_document_id,
                    source_url,
                    canonical_url,
                    source_origin,
                    source_family,
                    promotion_mode,
                    promotion_status,
                    reason,
                    citation_count,
                    evidence_count,
                    _json_dump(task_ids),
                    _json_dump(coverage_ids),
                    _json_dump(metadata),
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            row = connection.execute(
                """
                SELECT * FROM workspace_source_promotions
                WHERE workspace_id = ? AND research_run_id = ? AND run_source_id = ?
                """,
                (workspace_id, research_run_id, run_source_id),
            ).fetchone()
            assert row is not None
            return self._row_to_dict(row)
        finally:
            if managed:
                connection.close()

    def latest_for_source(
        self,
        workspace_source_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                """
                SELECT * FROM workspace_source_promotions
                WHERE workspace_source_id = ?
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """,
                (workspace_source_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["task_ids"] = _json_load(payload.pop("task_ids_json"), [])
        payload["coverage_ids"] = _json_load(payload.pop("coverage_ids_json"), [])
        payload["metadata"] = _json_load(payload.pop("metadata_json"), {})
        return payload


class IngestionJobRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        ingestion_job_id: str,
        workspace_source_id: str,
        asset_id: str | None,
        status: str,
        current_stage: str,
        progress_current: int,
        progress_total: int,
        parser_version: str,
        chunker_version: str,
        embedding_profile_id: str | None,
        idempotency_key: str,
        error_code: str | None,
        error_message: str | None,
        created_at: str,
        started_at: str | None = None,
        completed_at: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO ingestion_jobs (
                    ingestion_job_id, workspace_source_id, asset_id, status,
                    current_stage, progress_current, progress_total,
                    parser_version, chunker_version, embedding_profile_id,
                    idempotency_key, error_code, error_message, created_at,
                    started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ingestion_job_id,
                    workspace_source_id,
                    asset_id,
                    status,
                    current_stage,
                    progress_current,
                    progress_total,
                    parser_version,
                    chunker_version,
                    embedding_profile_id,
                    idempotency_key,
                    error_code,
                    error_message,
                    created_at,
                    started_at,
                    completed_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(ingestion_job_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, ingestion_job_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM ingestion_jobs WHERE ingestion_job_id = ?",
                (ingestion_job_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_workspace_source(
        self, workspace_source_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM ingestion_jobs
                WHERE workspace_source_id = ?
                ORDER BY created_at DESC
                """,
                (workspace_source_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def list_for_workspace(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT j.*
                FROM ingestion_jobs j
                JOIN workspace_sources s
                  ON s.workspace_source_id = j.workspace_source_id
                WHERE s.workspace_id = ?
                ORDER BY j.created_at DESC
                """,
                (workspace_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def update_fields(
        self,
        ingestion_job_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            values = list(fields.values()) + [ingestion_job_id]
            connection.execute(
                f"UPDATE ingestion_jobs SET {assignments} WHERE ingestion_job_id = ?",
                values,
            )
            if managed:
                connection.commit()
            row = self.get_by_id(ingestion_job_id, conn=connection)
            assert row is not None
            return row
        finally:
            if managed:
                connection.close()


class IngestionEventRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        ingestion_event_id: str,
        ingestion_job_id: str,
        event_type: str,
        payload: dict[str, Any],
        created_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO ingestion_events (
                    ingestion_event_id, ingestion_job_id, event_type,
                    payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ingestion_event_id,
                    ingestion_job_id,
                    event_type,
                    _json_dump(payload),
                    created_at,
                ),
            )
            if managed:
                connection.commit()
            return self.list_for_job(ingestion_job_id, conn=connection)[-1]
        finally:
            if managed:
                connection.close()

    def list_for_job(
        self, ingestion_job_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM ingestion_events
                WHERE ingestion_job_id = ?
                ORDER BY created_at ASC,
                    CASE event_type
                        WHEN 'job_started' THEN 10
                        WHEN 'stage_changed' THEN 20
                        WHEN 'progress_updated' THEN 30
                        WHEN 'asset_created' THEN 40
                        WHEN 'document_created' THEN 50
                        WHEN 'chunks_created' THEN 60
                        WHEN 'index_completed' THEN 70
                        WHEN 'job_completed' THEN 90
                        WHEN 'job_failed' THEN 95
                        ELSE 80
                    END ASC,
                    ingestion_event_id ASC
                """,
                (ingestion_job_id,),
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["payload"] = _json_load(payload.pop("payload_json"), {})
        return payload


class ConversationRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        conversation_id: str,
        workspace_id: str,
        conversation_type: str,
        title: str,
        run_id: str | None,
        report_id: str | None,
        parent_conversation_id: str | None,
        forked_from_message_id: str | None,
        status: str,
        created_at: str,
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO conversations (
                    conversation_id, workspace_id, conversation_type, title,
                    run_id, report_id, parent_conversation_id,
                    forked_from_message_id, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    workspace_id,
                    conversation_type,
                    title,
                    run_id,
                    report_id,
                    parent_conversation_id,
                    forked_from_message_id,
                    status,
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(conversation_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, conversation_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_workspace(
        self, workspace_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM conversations
                WHERE workspace_id = ?
                ORDER BY updated_at DESC
                """,
                (workspace_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def update_fields(
        self,
        conversation_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            values = list(fields.values()) + [conversation_id]
            connection.execute(
                f"UPDATE conversations SET {assignments} WHERE conversation_id = ?",
                values,
            )
            if managed:
                connection.commit()
            row = self.get_by_id(conversation_id, conn=connection)
            assert row is not None
            return row
        finally:
            if managed:
                connection.close()


class MessageRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        message_id: str,
        conversation_id: str,
        role: str,
        content: str,
        citations: list[dict],
        context_refs: list[dict],
        model_metadata: dict[str, Any] | None,
        created_at: str,
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO messages (
                    message_id, conversation_id, role, content, citations_json,
                    context_refs_json, model_metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    conversation_id,
                    role,
                    content,
                    _json_dump(citations),
                    _json_dump(context_refs),
                    _json_dump(model_metadata) if model_metadata is not None else None,
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(message_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, message_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM messages WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_conversation(
        self, conversation_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC, message_id ASC
                """,
                (conversation_id,),
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["citations"] = _json_load(payload.pop("citations_json"), [])
        payload["context_refs"] = _json_load(payload.pop("context_refs_json"), [])
        payload["model_metadata"] = _json_load(
            payload.pop("model_metadata_json"),
            None,
        )
        return payload


class ConversationAttachmentRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        *,
        attachment_id: str,
        conversation_id: str,
        asset_id: str,
        processing_status: str,
        context_mode: str,
        expires_at: str | None,
        promoted_workspace_source_id: str | None,
        created_at: str,
        updated_at: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO conversation_attachments (
                    attachment_id, conversation_id, asset_id, processing_status,
                    context_mode, expires_at, promoted_workspace_source_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attachment_id,
                    conversation_id,
                    asset_id,
                    processing_status,
                    context_mode,
                    expires_at,
                    promoted_workspace_source_id,
                    created_at,
                    updated_at,
                ),
            )
            if managed:
                connection.commit()
            return self.get_by_id(attachment_id, conn=connection)
        finally:
            if managed:
                connection.close()

    def get_by_id(
        self, attachment_id: str, *, conn: sqlite3.Connection | None = None
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                "SELECT * FROM conversation_attachments WHERE attachment_id = ?",
                (attachment_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def list_for_conversation(
        self, conversation_id: str, *, conn: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT * FROM conversation_attachments
                WHERE conversation_id = ?
                ORDER BY created_at DESC
                """,
                (conversation_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if managed:
                connection.close()

    def find_by_conversation_and_asset(
        self,
        *,
        conversation_id: str,
        asset_id: str,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any] | None:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            row = connection.execute(
                """
                SELECT * FROM conversation_attachments
                WHERE conversation_id = ? AND asset_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (conversation_id, asset_id),
            ).fetchone()
            return dict(row) if row else None
        finally:
            if managed:
                connection.close()

    def update_fields(
        self,
        attachment_id: str,
        *,
        fields: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            values = list(fields.values()) + [attachment_id]
            connection.execute(
                f"UPDATE conversation_attachments SET {assignments} WHERE attachment_id = ?",
                values,
            )
            if managed:
                connection.commit()
            row = self.get_by_id(attachment_id, conn=connection)
            assert row is not None
            return row
        finally:
            if managed:
                connection.close()
