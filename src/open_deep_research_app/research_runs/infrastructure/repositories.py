"""Phase 5 repositories for research runs, attempts, events, and artifacts."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_runs.domain.enums import (
    ResearchArtifactType,
    ResearchAttemptStatus,
    ResearchRunEventType,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
    ResearchRunEvent,
)
from open_deep_research_app.research_runs.domain.transitions import (
    can_transition_run,
    is_terminal_run,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _utc_now_dt() -> datetime:
    return datetime.now(UTC)


def _json_dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _json_load(text: str):
    return json.loads(text) if text else {}


def _row_to_run(row: dict) -> ResearchRun:
    return ResearchRun(
        research_run_id=row["research_run_id"],
        workspace_id=row["workspace_id"],
        snapshot_id=row["snapshot_id"],
        conversation_id=row["conversation_id"],
        trigger_message_id=row["trigger_message_id"],
        result_message_id=row["result_message_id"],
        status=ResearchRunStatus(row["status"]),
        outcome=(
            row["outcome"]
            if row["outcome"] is None
            else row["outcome"]
        ),
        current_attempt_id=row["current_attempt_id"],
        current_attempt_number=row["current_attempt_number"],
        idempotency_key=row["idempotency_key"],
        final_report_artifact_id=row["final_report_artifact_id"],
        latest_error_code=row["latest_error_code"],
        latest_error_message=row["latest_error_message"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        started_at=(
            datetime.fromisoformat(row["started_at"])
            if row["started_at"]
            else None
        ),
        completed_at=(
            datetime.fromisoformat(row["completed_at"])
            if row["completed_at"]
            else None
        ),
        canceled_at=(
            datetime.fromisoformat(row["canceled_at"])
            if row["canceled_at"]
            else None
        ),
    )


def _row_to_attempt(row: dict) -> ResearchRunAttempt:
    return ResearchRunAttempt(
        attempt_id=row["attempt_id"],
        research_run_id=row["research_run_id"],
        attempt_number=row["attempt_number"],
        status=ResearchAttemptStatus(row["status"]),
        worker_id=row["worker_id"],
        heartbeat_at=(
            datetime.fromisoformat(row["heartbeat_at"])
            if row["heartbeat_at"]
            else None
        ),
        snapshot_checksum=row["snapshot_checksum"],
        snapshot_schema_version=row["snapshot_schema_version"],
        compiler_version=row["compiler_version"],
        engine_version=row["engine_version"],
        evidence_store_path=row["evidence_store_path"],
        trace_dir=row["trace_dir"],
        artifact_dir=row["artifact_dir"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        failure_phase=row["failure_phase"],
        metrics_json=row["metrics_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
        started_at=(
            datetime.fromisoformat(row["started_at"])
            if row["started_at"]
            else None
        ),
        finished_at=(
            datetime.fromisoformat(row["finished_at"])
            if row["finished_at"]
            else None
        ),
    )


def _row_to_event(row: dict) -> ResearchRunEvent:
    return ResearchRunEvent(
        event_id=row["event_id"],
        research_run_id=row["research_run_id"],
        attempt_id=row["attempt_id"],
        sequence_number=row["sequence_number"],
        event_type=ResearchRunEventType(row["event_type"]),
        phase=row["phase"],
        payload_json=row["payload_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_artifact(row: dict) -> ResearchRunArtifact:
    return ResearchRunArtifact(
        artifact_id=row["artifact_id"],
        research_run_id=row["research_run_id"],
        attempt_id=row["attempt_id"],
        artifact_type=ResearchArtifactType(row["artifact_type"]),
        schema_version=row["schema_version"],
        content_json=row["content_json"],
        content_text=row["content_text"],
        file_path=row["file_path"],
        checksum=row["checksum"],
        metadata_json=row["metadata_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


class ResearchRunRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, run: ResearchRun) -> ResearchRun:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_runs
                   (research_run_id, workspace_id, snapshot_id, conversation_id,
                    trigger_message_id, result_message_id, status, outcome,
                    current_attempt_id, current_attempt_number, idempotency_key,
                    final_report_artifact_id, latest_error_code, latest_error_message,
                    created_at, updated_at, started_at, completed_at, canceled_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run.research_run_id,
                    run.workspace_id,
                    run.snapshot_id,
                    run.conversation_id,
                    run.trigger_message_id,
                    run.result_message_id,
                    run.status.value,
                    run.outcome.value if run.outcome else None,
                    run.current_attempt_id,
                    run.current_attempt_number,
                    run.idempotency_key,
                    run.final_report_artifact_id,
                    run.latest_error_code,
                    run.latest_error_message,
                    run.created_at.isoformat(),
                    run.updated_at.isoformat(),
                    run.started_at.isoformat() if run.started_at else None,
                    run.completed_at.isoformat() if run.completed_at else None,
                    run.canceled_at.isoformat() if run.canceled_at else None,
                ),
            )
            conn.commit()
        return self.get(run.research_run_id)

    def get(self, research_run_id: str) -> ResearchRun | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_runs
                   WHERE research_run_id = ?""",
                (research_run_id,),
            ).fetchone()
        return _row_to_run(dict(row)) if row else None

    def list_by_workspace(self, workspace_id: str) -> list[ResearchRun]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_runs
                   WHERE workspace_id = ?
                   ORDER BY created_at DESC""",
                (workspace_id,),
            ).fetchall()
        return [_row_to_run(dict(r)) for r in rows]

    def transition_status(
        self,
        research_run_id: str,
        from_status: ResearchRunStatus | None,
        to_status: ResearchRunStatus,
    ) -> ResearchRun | None:
        if from_status is not None and not can_transition_run(from_status, to_status):
            raise ValueError("INVALID_RUN_STATE_TRANSITION")
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            if from_status is not None:
                cur = conn.execute(
                    """UPDATE research_runs
                       SET status = ?, updated_at = ?
                       WHERE research_run_id = ? AND status = ?""",
                    (to_status.value, now, research_run_id, from_status.value),
                )
                if cur.rowcount == 0:
                    return None
            else:
                conn.execute(
                    """UPDATE research_runs
                       SET status = ?, updated_at = ?
                       WHERE research_run_id = ?""",
                    (to_status.value, now, research_run_id),
                )
            conn.commit()
        return self.get(research_run_id)

    def update_after_completion(
        self,
        research_run_id: str,
        outcome: str,
        completed_at: str,
        final_report_artifact_id: str | None = None,
        result_message_id: str | None = None,
    ) -> ResearchRun:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_runs
                   SET status = ?, outcome = ?, updated_at = ?, completed_at = ?,
                       final_report_artifact_id = COALESCE(?, final_report_artifact_id),
                       result_message_id = COALESCE(?, result_message_id)
                   WHERE research_run_id = ?""",
                (
                    ResearchRunStatus.completed.value,
                    outcome,
                    now,
                    completed_at,
                    final_report_artifact_id,
                    result_message_id,
                    research_run_id,
                ),
            )
            conn.commit()
        return self.get(research_run_id)

    def mark_retry(
        self,
        research_run_id: str,
        new_attempt_id: str,
        new_attempt_number: int,
    ) -> ResearchRun:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_runs
                   SET status = ?, current_attempt_id = ?,
                       current_attempt_number = ?, updated_at = ?,
                       latest_error_code = NULL, latest_error_message = NULL
                   WHERE research_run_id = ?""",
                (
                    ResearchRunStatus.queued.value,
                    new_attempt_id,
                    new_attempt_number,
                    now,
                    research_run_id,
                ),
            )
            conn.commit()
        return self.get(research_run_id)

    def mark_cancel(self, research_run_id: str) -> ResearchRun | None:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT status FROM research_runs WHERE research_run_id = ?",
                (research_run_id,),
            ).fetchone()
            if row is None:
                return None
            current = ResearchRunStatus(row["status"])
            if is_terminal_run(current):
                return self.get(research_run_id)

            new_status = ResearchRunStatus.cancel_requested
            if current == ResearchRunStatus.queued:
                new_status = ResearchRunStatus.canceled

            conn.execute(
                """UPDATE research_runs
                   SET status = ?, updated_at = ?, canceled_at = ?
                   WHERE research_run_id = ?""",
                (
                    new_status.value,
                    now,
                    now if new_status == ResearchRunStatus.canceled else None,
                    research_run_id,
                ),
            )
            conn.commit()
        return self.get(research_run_id)


class ResearchAttemptRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, attempt: ResearchRunAttempt) -> ResearchRunAttempt:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_attempts
                   (attempt_id, research_run_id, attempt_number, status,
                    worker_id, heartbeat_at, snapshot_checksum,
                    snapshot_schema_version, compiler_version, engine_version,
                    evidence_store_path, trace_dir, artifact_dir,
                    error_code, error_message, failure_phase, metrics_json,
                    created_at, started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    attempt.attempt_id,
                    attempt.research_run_id,
                    attempt.attempt_number,
                    attempt.status.value,
                    attempt.worker_id,
                    attempt.heartbeat_at.isoformat() if attempt.heartbeat_at else None,
                    attempt.snapshot_checksum,
                    attempt.snapshot_schema_version,
                    attempt.compiler_version,
                    attempt.engine_version,
                    attempt.evidence_store_path,
                    attempt.trace_dir,
                    attempt.artifact_dir,
                    attempt.error_code,
                    attempt.error_message,
                    attempt.failure_phase,
                    attempt.metrics_json,
                    attempt.created_at.isoformat(),
                    attempt.started_at.isoformat() if attempt.started_at else None,
                    attempt.finished_at.isoformat() if attempt.finished_at else None,
                ),
            )
            conn.commit()
        return self.get(attempt.attempt_id)

    def get(self, attempt_id: str) -> ResearchRunAttempt | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_attempts
                   WHERE attempt_id = ?""",
                (attempt_id,),
            ).fetchone()
        return _row_to_attempt(dict(row)) if row else None

    def list_by_run(self, research_run_id: str) -> list[ResearchRunAttempt]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_attempts
                   WHERE research_run_id = ?
                   ORDER BY attempt_number DESC""",
                (research_run_id,),
            ).fetchall()
        return [_row_to_attempt(dict(r)) for r in rows]

    def claim_queued(
        self,
        attempt_id: str,
        worker_id: str,
        run_repo: ResearchRunRepository | None = None,
    ) -> ResearchRunAttempt | None:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            cur = conn.execute(
                """UPDATE research_attempts
                   SET status = ?, worker_id = ?, started_at = ?, heartbeat_at = ?
                   WHERE attempt_id = ? AND status = ?""",
                (
                    ResearchAttemptStatus.running.value,
                    worker_id,
                    now,
                    now,
                    attempt_id,
                    ResearchAttemptStatus.queued.value,
                ),
            )
            if cur.rowcount == 0:
                conn.commit()
                return None

            attempt_row = conn.execute(
                """SELECT * FROM research_attempts
                   WHERE attempt_id = ?""",
                (attempt_id,),
            ).fetchone()
            if attempt_row is None:
                conn.commit()
                return None
            attempt = _row_to_attempt(dict(attempt_row))

            if run_repo is not None:
                run_row = conn.execute(
                    """SELECT status FROM research_runs
                       WHERE research_run_id = ?""",
                    (attempt.research_run_id,),
                ).fetchone()
                if run_row and run_row["status"] == ResearchRunStatus.queued.value:
                    conn.execute(
                        """UPDATE research_runs
                           SET status = ?, updated_at = ?, started_at = ?
                           WHERE research_run_id = ? AND status = ?""",
                        (
                            ResearchRunStatus.running.value,
                            now,
                            now,
                            attempt.research_run_id,
                            ResearchRunStatus.queued.value,
                        ),
                    )

            conn.commit()
        return attempt

    def mark_completed(
        self,
        attempt_id: str,
        metrics_json: str | None = None,
    ) -> ResearchRunAttempt:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_attempts
                   SET status = ?, finished_at = ?,
                       metrics_json = COALESCE(?, metrics_json)
                   WHERE attempt_id = ?""",
                (
                    ResearchAttemptStatus.completed.value,
                    now,
                    metrics_json,
                    attempt_id,
                ),
            )
            conn.commit()
        return self.get(attempt_id)

    def mark_failed(
        self,
        attempt_id: str,
        error_code: str | None = None,
        error_message: str | None = None,
        failure_phase: str | None = None,
    ) -> ResearchRunAttempt:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_attempts
                   SET status = ?, finished_at = ?, error_code = ?,
                       error_message = ?, failure_phase = ?
                   WHERE attempt_id = ?""",
                (
                    ResearchAttemptStatus.failed.value,
                    now,
                    error_code,
                    error_message,
                    failure_phase,
                    attempt_id,
                ),
            )
            conn.commit()
        return self.get(attempt_id)

    def mark_interrupted(
        self,
        attempt_id: str,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> ResearchRunAttempt:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_attempts
                   SET status = ?, finished_at = ?, error_code = ?,
                       error_message = ?
                   WHERE attempt_id = ?""",
                (
                    ResearchAttemptStatus.interrupted.value,
                    now,
                    error_code,
                    error_message,
                    attempt_id,
                ),
            )
            conn.commit()
        return self.get(attempt_id)

    def update_fields(
        self,
        attempt_id: str,
        fields: dict[str, object],
    ) -> ResearchRunAttempt:
        allowed = {
            "artifact_dir", "trace_dir", "evidence_store_path",
            "heartbeat_at", "error_code", "error_message",
            "failure_phase", "metrics_json", "snapshot_checksum",
            "snapshot_schema_version", "compiler_version", "engine_version",
        }
        safe = {k: v for k, v in fields.items() if k in allowed}
        if not safe:
            return self.get(attempt_id)
        assignments = ", ".join(f"{key} = ?" for key in safe)
        values = list(safe.values()) + [attempt_id]
        with get_connection(self._db_path) as conn:
            conn.execute(
                f"UPDATE research_attempts SET {assignments} WHERE attempt_id = ?",
                values,
            )
            conn.commit()
        return self.get(attempt_id)


class ResearchEventRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def append(self, event: ResearchRunEvent) -> ResearchRunEvent:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT COALESCE(MAX(sequence_number), -1)
                   FROM research_run_events
                   WHERE research_run_id = ?""",
                (event.research_run_id,),
            ).fetchone()
            next_seq = row[0] + 1

            conn.execute(
                """INSERT INTO research_run_events
                   (event_id, research_run_id, attempt_id, sequence_number,
                    event_type, phase, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.event_id,
                    event.research_run_id,
                    event.attempt_id,
                    next_seq,
                    event.event_type.value,
                    event.phase,
                    event.payload_json,
                    event.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(event.event_id)

    def get(self, event_id: str) -> ResearchRunEvent | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_run_events
                   WHERE event_id = ?""",
                (event_id,),
            ).fetchone()
        return _row_to_event(dict(row)) if row else None

    def list_by_run(self, research_run_id: str) -> list[ResearchRunEvent]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_run_events
                   WHERE research_run_id = ?
                   ORDER BY sequence_number ASC""",
                (research_run_id,),
            ).fetchall()
        return [_row_to_event(dict(r)) for r in rows]


class ResearchArtifactRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, artifact: ResearchRunArtifact) -> ResearchRunArtifact:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_run_artifacts
                   (artifact_id, research_run_id, attempt_id, artifact_type,
                    schema_version, content_json, content_text, file_path,
                    checksum, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    artifact.artifact_id,
                    artifact.research_run_id,
                    artifact.attempt_id,
                    artifact.artifact_type.value,
                    artifact.schema_version,
                    artifact.content_json,
                    artifact.content_text,
                    artifact.file_path,
                    artifact.checksum,
                    artifact.metadata_json,
                    artifact.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(artifact.artifact_id)

    def get(self, artifact_id: str) -> ResearchRunArtifact | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_run_artifacts
                   WHERE artifact_id = ?""",
                (artifact_id,),
            ).fetchone()
        return _row_to_artifact(dict(row)) if row else None

    def list_by_run(self, research_run_id: str) -> list[ResearchRunArtifact]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_run_artifacts
                   WHERE research_run_id = ?
                   ORDER BY created_at DESC""",
                (research_run_id,),
            ).fetchall()
        return [_row_to_artifact(dict(r)) for r in rows]
