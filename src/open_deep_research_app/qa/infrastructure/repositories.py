"""SQLite repositories for Phase 3 QA persistence."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.qa.domain.enums import QARunStatus
from open_deep_research_app.qa.domain.errors import QA_RUN_INVALID_STATE
from open_deep_research_app.qa.domain.models import MessageCitationRecord, QARunRecord


def _json_dump(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_load(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


class QARunRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create(
        self,
        qa_run: QARunRecord,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> QARunRecord:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            source_scope_json = qa_run.source_scope_json
            if source_scope_json is None:
                source_scope_json = {}
            connection.execute(
                """
                INSERT INTO qa_runs (
                    qa_run_id, workspace_id, conversation_id, user_message_id,
                    assistant_message_id, status, original_query, retrieval_query,
                    source_scope_json, retrieval_profile, evidence_pack_json,
                    retrieval_trace_json, model_name, token_usage_json,
                    latency_ms, insufficient_evidence, error_code, error_message,
                    created_at, updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qa_run.qa_run_id,
                    qa_run.workspace_id,
                    qa_run.conversation_id,
                    qa_run.user_message_id,
                    qa_run.assistant_message_id,
                    qa_run.status.value,
                    qa_run.original_query,
                    qa_run.retrieval_query,
                    _json_dump(source_scope_json),
                    qa_run.retrieval_profile,
                    _json_dump(qa_run.evidence_pack_json),
                    _json_dump(qa_run.retrieval_trace_json),
                    qa_run.model_name,
                    _json_dump(qa_run.token_usage_json),
                    qa_run.latency_ms,
                    1 if qa_run.insufficient_evidence else 0,
                    qa_run.error_code,
                    qa_run.error_message,
                    qa_run.created_at,
                    qa_run.updated_at,
                    qa_run.completed_at,
                ),
            )
            if managed:
                connection.commit()
            return qa_run
        finally:
            if managed:
                connection.close()

    def get(self, qa_run_id: str) -> QARunRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM qa_runs WHERE qa_run_id = ?",
                (qa_run_id,),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def get_by_user_message(self, message_id: str) -> QARunRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM qa_runs WHERE user_message_id = ?",
                (message_id,),
            ).fetchone()
        return self._row_to_model(row) if row else None

    def list_for_workspace(self, workspace_id: str) -> list[QARunRecord]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM qa_runs
                WHERE workspace_id = ?
                ORDER BY created_at DESC
                """,
                (workspace_id,),
            ).fetchall()
        return [self._row_to_model(row) for row in rows]

    def transition(
        self,
        qa_run_id: str,
        from_statuses: set[QARunStatus],
        to_status: QARunStatus,
        conn: sqlite3.Connection | None = None,
        **updates,
    ) -> QARunRecord:
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        normalized = dict(updates)
        if "source_scope_json" in normalized:
            normalized["source_scope_json"] = _json_dump(normalized["source_scope_json"])
        if "evidence_pack_json" in normalized:
            normalized["evidence_pack_json"] = _json_dump(normalized["evidence_pack_json"])
        if "retrieval_trace_json" in normalized:
            normalized["retrieval_trace_json"] = _json_dump(normalized["retrieval_trace_json"])
        if "token_usage_json" in normalized:
            normalized["token_usage_json"] = _json_dump(normalized["token_usage_json"])
        if "insufficient_evidence" in normalized:
            normalized["insufficient_evidence"] = 1 if normalized["insufficient_evidence"] else 0
        assignments = ", ".join(f"{key} = ?" for key in normalized)
        values = [to_status.value, *normalized.values(), qa_run_id, *[status.value for status in from_statuses]]
        placeholders = ", ".join("?" for _ in from_statuses)
        try:
            cursor = connection.execute(
                f"""
                UPDATE qa_runs
                SET status = ?, {assignments}
                WHERE qa_run_id = ?
                AND status IN ({placeholders})
                """,
                values,
            )
            if cursor.rowcount != 1:
                raise AppError(
                    code=QA_RUN_INVALID_STATE,
                    message="QARun cannot transition from its current status.",
                    status_code=409,
                )
            if managed:
                connection.commit()
            row = connection.execute(
                "SELECT * FROM qa_runs WHERE qa_run_id = ?",
                (qa_run_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_model(row)
        finally:
            if managed:
                connection.close()

    def mark_failed(
        self,
        qa_run_id: str,
        *,
        from_statuses: set[QARunStatus],
        error_code: str,
        error_message: str,
        updated_at: str,
        completed_at: str | None = None,
    ) -> QARunRecord:
        return self.transition(
            qa_run_id,
            from_statuses=from_statuses,
            to_status=QARunStatus.FAILED,
            error_code=error_code,
            error_message=error_message,
            updated_at=updated_at,
            completed_at=completed_at,
        )

    @staticmethod
    def _row_to_model(row: sqlite3.Row | dict[str, Any]) -> QARunRecord:
        payload = dict(row)
        payload["status"] = QARunStatus(payload["status"])
        payload["source_scope_json"] = _json_load(payload.get("source_scope_json"), {})
        payload["evidence_pack_json"] = _json_load(payload.get("evidence_pack_json"), None)
        payload["retrieval_trace_json"] = _json_load(payload.get("retrieval_trace_json"), None)
        payload["token_usage_json"] = _json_load(payload.get("token_usage_json"), None)
        payload["insufficient_evidence"] = bool(payload.get("insufficient_evidence"))
        return QARunRecord.model_validate(payload)


class MessageCitationRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def create_many(
        self,
        citations: list[MessageCitationRecord],
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        if not citations:
            return
        managed = conn is None
        connection = conn or get_connection(self.db_path)
        try:
            connection.executemany(
                """
                INSERT INTO message_citations (
                    citation_id, assistant_message_id, citation_index, chunk_id,
                    document_id, workspace_source_id, source_title, source_type,
                    source_url, page_num, section_title, text_snapshot,
                    parent_chunk_id, global_evidence_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        citation.citation_id,
                        citation.assistant_message_id,
                        citation.citation_index,
                        citation.chunk_id,
                        citation.document_id,
                        citation.workspace_source_id,
                        citation.source_title,
                        citation.source_type,
                        citation.source_url,
                        citation.page_num,
                        citation.section_title,
                        citation.text_snapshot,
                        citation.parent_chunk_id,
                        citation.global_evidence_ref,
                        citation.created_at,
                    )
                    for citation in citations
                ],
            )
            if managed:
                connection.commit()
        finally:
            if managed:
                connection.close()

    def list_by_message(self, assistant_message_id: str) -> list[MessageCitationRecord]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM message_citations
                WHERE assistant_message_id = ?
                ORDER BY citation_index ASC
                """,
                (assistant_message_id,),
            ).fetchall()
        return [
            MessageCitationRecord.model_validate(dict(row))
            for row in rows
        ]
