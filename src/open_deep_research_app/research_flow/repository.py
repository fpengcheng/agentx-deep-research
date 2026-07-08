"""Research Flow session repository."""

import json
import sqlite3
from datetime import UTC, datetime

from open_deep_research_app.research_flow.domain.enums import (
    ACTIVE_STATUSES,
    ResearchSessionStatus,
)
from open_deep_research_app.research_flow.domain.models import (
    DAGPlanDraft,
    ResearchSession,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix

CreateTableSQL = """
CREATE TABLE IF NOT EXISTS research_sessions (
    research_session_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    question TEXT NOT NULL,
    title TEXT,

    source_scope_mode TEXT DEFAULT 'all_ready',
    selected_source_ids_json TEXT DEFAULT '[]',
    allow_external_search INTEGER DEFAULT 0,
    depth TEXT DEFAULT 'deep',
    review_mode TEXT DEFAULT 'auto',
    source_scope TEXT DEFAULT 'workspace_only',
    model_matrix_json TEXT DEFAULT '{}',

    status TEXT DEFAULT 'created',
    current_stage TEXT DEFAULT 'created',

    plan_id TEXT,
    plan_version_id TEXT,
    coverage_plan_id TEXT,
    coverage_version_id TEXT,
    dag_plan_draft_json TEXT,

    snapshot_id TEXT,
    research_run_id TEXT,
    report_version_id TEXT,
    verification_id TEXT,

    coverage_plan_review_deadline_at TEXT,
    dag_plan_review_deadline_at TEXT,

    auto_confirm_coverage_plan INTEGER DEFAULT 1,
    auto_confirm_dag_plan INTEGER DEFAULT 1,

    coverage_plan_review_seconds INTEGER DEFAULT 60,
    dag_plan_review_seconds INTEGER DEFAULT 60,

    failed_stage TEXT,
    error_code TEXT,
    error_message TEXT,
    retryable INTEGER DEFAULT 1,

    assistant_conversation_id TEXT,

    created_at TEXT NOT NULL,
    updated_at TEXT,
    completed_at TEXT
)
"""

CreateIndexSql = [
    "CREATE INDEX IF NOT EXISTS idx_research_sessions_workspace ON research_sessions(workspace_id)",
    "CREATE INDEX IF NOT EXISTS idx_research_sessions_status ON research_sessions(status)",
    "CREATE INDEX IF NOT EXISTS idx_research_sessions_run ON research_sessions(research_run_id)",
]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ResearchSessionRepository:
    def __init__(self, db_path: str | None = None) -> None:
        from open_deep_research_app.storage.paths import get_app_db_path

        self._db_path = db_path or get_app_db_path()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def ensure_table(self) -> None:
        with self._conn() as conn:
            conn.execute(CreateTableSQL)
            self._ensure_columns(conn)
            for sql in CreateIndexSql:
                conn.execute(sql)

    @staticmethod
    def _ensure_columns(conn: sqlite3.Connection) -> None:
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(research_sessions)").fetchall()
        }
        columns = {
            "depth": "TEXT DEFAULT 'deep'",
            "review_mode": "TEXT DEFAULT 'auto'",
            "source_scope": "TEXT DEFAULT 'workspace_only'",
            "model_matrix_json": "TEXT DEFAULT '{}'",
        }
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(
                    f"ALTER TABLE research_sessions ADD COLUMN {name} {definition}"
                )

    def create(self, session: ResearchSession) -> ResearchSession:
        self.ensure_table()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO research_sessions (
                    research_session_id, workspace_id, question, title,
                    source_scope_mode, selected_source_ids_json, allow_external_search,
                    depth, review_mode, source_scope, model_matrix_json,
                    status, current_stage,
                    plan_id, plan_version_id, coverage_plan_id, coverage_version_id,
                    dag_plan_draft_json,
                    snapshot_id, research_run_id, report_version_id, verification_id,
                    coverage_plan_review_deadline_at, dag_plan_review_deadline_at,
                    auto_confirm_coverage_plan, auto_confirm_dag_plan,
                    coverage_plan_review_seconds, dag_plan_review_seconds,
                    failed_stage, error_code, error_message, retryable,
                    assistant_conversation_id,
                    created_at, updated_at, completed_at
                ) VALUES (
                    ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?, ?, ?,
                    ?,
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?,
                    ?, ?, ?, ?,
                    ?,
                    ?, ?, ?
                )
                """,
                (
                    session.research_session_id,
                    session.workspace_id,
                    session.question,
                    session.title,
                    session.source_scope_mode,
                    json.dumps(session.selected_workspace_source_ids),
                    int(session.allow_external_search),
                    session.depth,
                    session.review_mode,
                    session.source_scope,
                    session.model_matrix.model_dump_json(),
                    session.status,
                    session.current_stage,
                    session.plan_id,
                    session.plan_version_id,
                    session.coverage_plan_id,
                    session.coverage_version_id,
                    session.dag_plan_draft.model_dump_json() if session.dag_plan_draft else None,
                    session.snapshot_id,
                    session.research_run_id,
                    session.report_version_id,
                    session.verification_id,
                    session.coverage_plan_review_deadline_at,
                    session.dag_plan_review_deadline_at,
                    int(session.auto_confirm_coverage_plan),
                    int(session.auto_confirm_dag_plan),
                    session.coverage_plan_review_seconds,
                    session.dag_plan_review_seconds,
                    session.failed_stage,
                    session.error_code,
                    session.error_message,
                    int(session.retryable),
                    session.assistant_conversation_id,
                    session.created_at or _now_iso(),
                    session.updated_at,
                    session.completed_at,
                ),
            )
        return session

    def get(self, session_id: str) -> ResearchSession | None:
        self.ensure_table()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM research_sessions WHERE research_session_id = ?",
                (session_id,),
            ).fetchone()
            return self._row_to_session(row) if row else None

    def list_by_workspace(self, workspace_id: str, limit: int = 20) -> list[ResearchSession]:
        self.ensure_table()
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM research_sessions WHERE workspace_id = ? ORDER BY created_at DESC LIMIT ?",
                (workspace_id, limit),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def find_active_by_workspace(self, workspace_id: str) -> ResearchSession | None:
        self.ensure_table()
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        with self._conn() as conn:
            row = conn.execute(
                f"SELECT * FROM research_sessions WHERE workspace_id = ? AND status IN ({placeholders}) ORDER BY created_at DESC LIMIT 1",
                (workspace_id, *[s.value for s in ACTIVE_STATUSES]),
            ).fetchone()
            return self._row_to_session(row) if row else None

    def find_expired_coverage_reviews(self) -> list[ResearchSession]:
        self.ensure_table()
        now = _now_iso()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM research_sessions
                WHERE status = ? AND auto_confirm_coverage_plan = 1
                  AND coverage_plan_review_deadline_at IS NOT NULL
                  AND coverage_plan_review_deadline_at <= ?
                """,
                (ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value, now),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def find_expired_dag_reviews(self) -> list[ResearchSession]:
        self.ensure_table()
        now = _now_iso()
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM research_sessions
                WHERE status = ? AND auto_confirm_dag_plan = 1
                  AND dag_plan_review_deadline_at IS NOT NULL
                  AND dag_plan_review_deadline_at <= ?
                """,
                (ResearchSessionStatus.DAG_PLAN_REVIEW.value, now),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def find_research_running(self) -> list[ResearchSession]:
        self.ensure_table()
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM research_sessions WHERE status = ?",
                (ResearchSessionStatus.RESEARCH_RUNNING.value,),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def find_report_generating(self) -> list[ResearchSession]:
        self.ensure_table()
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM research_sessions WHERE status = ?",
                (ResearchSessionStatus.REPORT_GENERATING.value,),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def update(self, session: ResearchSession) -> None:
        self.ensure_table()
        session.updated_at = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE research_sessions SET
                    status = ?, current_stage = ?,
                    depth = ?, review_mode = ?, source_scope = ?, model_matrix_json = ?,
                    plan_id = ?, plan_version_id = ?,
                    coverage_plan_id = ?, coverage_version_id = ?,
                    dag_plan_draft_json = ?,
                    snapshot_id = ?, research_run_id = ?,
                    report_version_id = ?, verification_id = ?,
                    coverage_plan_review_deadline_at = ?,
                    dag_plan_review_deadline_at = ?,
                    auto_confirm_coverage_plan = ?,
                    auto_confirm_dag_plan = ?,
                    failed_stage = ?, error_code = ?, error_message = ?,
                    retryable = ?,
                    assistant_conversation_id = ?,
                    updated_at = ?, completed_at = ?
                WHERE research_session_id = ?
                """,
                (
                    session.status,
                    session.current_stage,
                    session.depth,
                    session.review_mode,
                    session.source_scope,
                    session.model_matrix.model_dump_json(),
                    session.plan_id,
                    session.plan_version_id,
                    session.coverage_plan_id,
                    session.coverage_version_id,
                    session.dag_plan_draft.model_dump_json() if session.dag_plan_draft else None,
                    session.snapshot_id,
                    session.research_run_id,
                    session.report_version_id,
                    session.verification_id,
                    session.coverage_plan_review_deadline_at,
                    session.dag_plan_review_deadline_at,
                    int(session.auto_confirm_coverage_plan),
                    int(session.auto_confirm_dag_plan),
                    session.failed_stage,
                    session.error_code,
                    session.error_message,
                    int(session.retryable),
                    session.assistant_conversation_id,
                    session.updated_at,
                    session.completed_at,
                    session.research_session_id,
                ),
            )

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> ResearchSession:
        dag_draft = None
        dag_json = row["dag_plan_draft_json"]
        if dag_json:
            try:
                dag_draft = DAGPlanDraft.model_validate_json(dag_json)
            except Exception:
                dag_draft = None

        return ResearchSession(
            research_session_id=row["research_session_id"],
            workspace_id=row["workspace_id"],
            question=row["question"],
            title=row["title"],
            source_scope_mode=row["source_scope_mode"],
            selected_workspace_source_ids=json.loads(row["selected_source_ids_json"] or "[]"),
            allow_external_search=bool(row["allow_external_search"]),
            depth=row["depth"] or "deep",
            review_mode=row["review_mode"] or "auto",
            source_scope=row["source_scope"] or "workspace_only",
            model_matrix=WorkspaceModelMatrix.model_validate_json(
                row["model_matrix_json"] or "{}"
            ),
            status=row["status"],
            current_stage=row["current_stage"],
            plan_id=row["plan_id"],
            plan_version_id=row["plan_version_id"],
            coverage_plan_id=row["coverage_plan_id"],
            coverage_version_id=row["coverage_version_id"],
            dag_plan_draft=dag_draft,
            snapshot_id=row["snapshot_id"],
            research_run_id=row["research_run_id"],
            report_version_id=row["report_version_id"],
            verification_id=row["verification_id"],
            coverage_plan_review_deadline_at=row["coverage_plan_review_deadline_at"],
            dag_plan_review_deadline_at=row["dag_plan_review_deadline_at"],
            auto_confirm_coverage_plan=bool(row["auto_confirm_coverage_plan"]),
            auto_confirm_dag_plan=bool(row["auto_confirm_dag_plan"]),
            coverage_plan_review_seconds=row["coverage_plan_review_seconds"],
            dag_plan_review_seconds=row["dag_plan_review_seconds"],
            failed_stage=row["failed_stage"],
            error_code=row["error_code"],
            error_message=row["error_message"],
            retryable=bool(row["retryable"]),
            assistant_conversation_id=row["assistant_conversation_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
        )
