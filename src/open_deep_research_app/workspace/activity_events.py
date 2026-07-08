"""Workspace activity event persistence for UI timelines."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


CREATE_ACTIVITY_EVENTS_SQL = """
CREATE TABLE IF NOT EXISTS workspace_activity_events (
    workspace_activity_event_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    item_type TEXT NOT NULL,
    item_id TEXT NOT NULL,
    parent_id TEXT NULL,
    title TEXT NOT NULL,
    status TEXT NULL,
    target_url TEXT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
)
"""


CREATE_ACTIVITY_EVENTS_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_workspace_activity_events_workspace
ON workspace_activity_events(workspace_id, created_at)
"""


class WorkspaceActivityEventRepository:
    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = Path(db_path) if db_path else None

    def ensure_table(self) -> None:
        with get_connection(self._db_path) as conn:
            conn.execute(CREATE_ACTIVITY_EVENTS_SQL)
            conn.execute(CREATE_ACTIVITY_EVENTS_INDEX_SQL)

    def record(
        self,
        *,
        workspace_id: str,
        event_type: str,
        item_type: str,
        item_id: str,
        title: str,
        status: str | None = None,
        parent_id: str | None = None,
        target_url: str | None = None,
        metadata: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> str:
        self.ensure_table()
        event_id = uuid7_str()
        payload = dict(metadata or {})
        payload.setdefault("event", event_type)
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO workspace_activity_events (
                    workspace_activity_event_id, workspace_id, event_type,
                    item_type, item_id, parent_id, title, status, target_url,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    workspace_id,
                    event_type,
                    item_type,
                    item_id,
                    parent_id,
                    title,
                    status,
                    target_url,
                    json.dumps(payload),
                    created_at or _utc_now(),
                ),
            )
        return event_id
