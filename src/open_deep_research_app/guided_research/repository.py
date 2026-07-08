"""Guided Research Session repository."""

from __future__ import annotations

import json
from datetime import datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.guided_research.domain.models import GuidedResearchSession


class GuidedResearchSessionRepository:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def create(self, session: GuidedResearchSession) -> GuidedResearchSession:
        with get_connection(self._db_path) as conn:
            # Drop old table to handle schema changes during development
            conn.execute("DROP TABLE IF EXISTS guided_research_sessions")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS guided_research_sessions (
                    session_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    title TEXT,
                    source_scope_mode TEXT NOT NULL DEFAULT 'all_ready',
                    selected_source_ids_json TEXT NOT NULL DEFAULT '[]',
                    allow_external_search INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    coverage_id TEXT,
                    coverage_version_id TEXT,
                    dag_plan_id TEXT,
                    snapshot_id TEXT,
                    research_run_id TEXT,
                    report_version_id TEXT,
                    review_deadline_at TEXT,
                    review_seconds INTEGER NOT NULL DEFAULT 60,
                    auto_confirm INTEGER NOT NULL DEFAULT 1,
                    error_code TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    completed_at TEXT
                )
            """)
            conn.execute(
                """INSERT INTO guided_research_sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (session.session_id, session.workspace_id, session.question, session.title,
                 session.source_scope_mode, json.dumps(session.selected_workspace_source_ids),
                 1 if session.allow_external_search else 0, session.status,
                 session.coverage_id, session.coverage_version_id, session.dag_plan_id,
                 session.snapshot_id, session.research_run_id, session.report_version_id,
                 session.review_deadline_at.isoformat() if session.review_deadline_at else None,
                 session.review_seconds, 1 if session.auto_confirm else 0,
                 session.error_code, session.error_message, session.created_at.isoformat(),
                 None, None),
            )
        return session

    def get(self, session_id: str) -> GuidedResearchSession | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute("SELECT * FROM guided_research_sessions WHERE session_id=?", (session_id,)).fetchone()
        return self._row_to_session(dict(row)) if row else None

    def list_by_workspace(self, workspace_id: str, limit: int = 20) -> list[GuidedResearchSession]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM guided_research_sessions WHERE workspace_id=? ORDER BY created_at DESC LIMIT ?",
                (workspace_id, limit),
            ).fetchall()
        return [self._row_to_session(dict(r)) for r in rows]

    def find_expired_reviews(self) -> list[GuidedResearchSession]:
        now = datetime.now().isoformat()
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM guided_research_sessions WHERE status='coverage_review' AND review_deadline_at<=?",
                (now,),
            ).fetchall()
        return [self._row_to_session(dict(r)) for r in rows]

    def update(self, session: GuidedResearchSession) -> None:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE guided_research_sessions SET status=?, coverage_id=?, coverage_version_id=?,
                   dag_plan_id=?, snapshot_id=?, research_run_id=?, report_version_id=?,
                   review_deadline_at=?, error_code=?, error_message=?, updated_at=?
                   WHERE session_id=?""",
                (session.status, session.coverage_id, session.coverage_version_id,
                 session.dag_plan_id, session.snapshot_id, session.research_run_id, session.report_version_id,
                 session.review_deadline_at.isoformat() if session.review_deadline_at else None,
                 session.error_code, session.error_message,
                 datetime.now().isoformat(), session.session_id),
            )

    @staticmethod
    def _row_to_session(r: dict) -> GuidedResearchSession:
        return GuidedResearchSession(
            session_id=r["session_id"], workspace_id=r["workspace_id"],
            question=r["question"], title=r.get("title"),
            source_scope_mode=r.get("source_scope_mode", "all_ready"),
            selected_workspace_source_ids=json.loads(r.get("selected_source_ids_json", "[]")),
            allow_external_search=bool(r.get("allow_external_search", 0)),
            status=r["status"],
            coverage_id=r.get("coverage_id"), coverage_version_id=r.get("coverage_version_id"),
            dag_plan_id=r.get("dag_plan_id"), snapshot_id=r.get("snapshot_id"),
            research_run_id=r.get("research_run_id"), report_version_id=r.get("report_version_id"),
            review_deadline_at=datetime.fromisoformat(r["review_deadline_at"]) if r.get("review_deadline_at") else None,
            review_seconds=int(r.get("review_seconds", 60)),
            auto_confirm=bool(r.get("auto_confirm", 1)),
            error_code=r.get("error_code"), error_message=r.get("error_message"),
            created_at=datetime.fromisoformat(r["created_at"]),
            updated_at=datetime.fromisoformat(r["updated_at"]) if r.get("updated_at") else None,
            completed_at=datetime.fromisoformat(r["completed_at"]) if r.get("completed_at") else None,
        )
