"""Research Flow read model service — aggregates session + plan + coverage + dag + run + report."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
)
from open_deep_research_app.research_flow.domain.enums import (
    ResearchSessionStatus,
)
from open_deep_research_app.research_flow.repository import ResearchSessionRepository
from open_deep_research_app.storage.paths import get_app_db_path
from open_deep_research_app.ui_read_models.application.report_view_service import (
    ReportViewService,
)
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)


def _parse_json(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    if isinstance(value, dict | list):
        return value
    try:
        return json.loads(str(value))
    except json.JSONDecodeError:
        return fallback


def _remaining_seconds(deadline_at: str | None) -> int | None:
    if not deadline_at:
        return None
    try:
        deadline = datetime.fromisoformat(deadline_at)
    except ValueError:
        return None
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return max(0, int((deadline - datetime.now(UTC)).total_seconds()))


class ResearchFlowReadModelService:
    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or get_app_db_path()
        self._session_repo = ResearchSessionRepository(self._db_path)
        self._plan_repo = ResearchPlanRepository(self._db_path)
        self._cov_repo = CoveragePlanRepository(self._db_path)
        self._run_view = ResearchRunViewService(self._db_path)
        self._report_view = ReportViewService(self._db_path)

    def get_session_read_model(self, workspace_id: str, session_id: str) -> dict | None:
        session = self._session_repo.get(session_id)
        if not session or session.workspace_id != workspace_id:
            return None

        result: dict = {
            "research_session_id": session.research_session_id,
            "workspace_id": session.workspace_id,
            "question": session.question,
            "title": session.title,
            "status": session.status,
            "current_stage": session.current_stage,
            "source_scope_mode": session.source_scope_mode,
            "selected_workspace_source_ids": session.selected_workspace_source_ids,
            "allow_external_search": session.allow_external_search,
            "depth": session.depth,
            "review_mode": session.review_mode,
            "source_scope": session.source_scope,
            "model_matrix": session.model_matrix.model_dump(mode="json"),
            "auto_confirm_coverage_plan": session.auto_confirm_coverage_plan,
            "auto_confirm_dag_plan": session.auto_confirm_dag_plan,
            "failed_stage": session.failed_stage,
            "error_code": session.error_code,
            "error_message": session.error_message,
            "retryable": session.retryable,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "completed_at": session.completed_at,
            "plan_id": session.plan_id,
            "plan_version_id": session.plan_version_id,
            "coverage_plan_id": session.coverage_plan_id,
            "coverage_version_id": session.coverage_version_id,
            "snapshot_id": session.snapshot_id,
            "research_run_id": session.research_run_id,
            "report_version_id": session.report_version_id,
            "verification_id": session.verification_id,
            "assistant_conversation_id": session.assistant_conversation_id,
            "assistant": {
                "conversation_id": session.assistant_conversation_id,
            },
            "coverage_plan": None,
            "dag_plan": None,
            "research_run": None,
            "research_run_detail": None,
            "report": None,
            "report_detail": None,
            "verification": None,
            "review": None,
            "events": [],
            "errors": [],
        }

        if session.coverage_version_id:
            cov_version = self._cov_repo.get_version(workspace_id, session.coverage_version_id)
            if cov_version:
                result["coverage_plan"] = {
                    "coverage_plan_id": cov_version.coverage_plan_id,
                    "coverage_version_id": cov_version.coverage_version_id,
                    "status": cov_version.status.value if hasattr(cov_version.status, 'value') else str(cov_version.status),
                    "content_hash": cov_version.content_hash,
                    "generation_method": cov_version.generation_method.value if hasattr(cov_version.generation_method, 'value') else str(cov_version.generation_method),
                    "generation_metadata": cov_version.generation_metadata,
                    "items": [
                        {
                            "coverage_item_id": item.coverage_item_id,
                            "item_key": item.item_key,
                            "title": item.title,
                            "description": item.description,
                            "category": item.category.value if hasattr(item.category, 'value') else str(item.category),
                            "priority": item.priority.value if hasattr(item.priority, 'value') else str(item.priority),
                            "acceptance_criteria": item.acceptance_criteria,
                            "required_source_families": item.required_source_families,
                            "minimum_evidence_count": item.minimum_evidence_count,
                            "dependencies": item.dependencies,
                            "related_key_question_keys": item.related_key_question_keys,
                            "expected_output": item.expected_output,
                            "notes": item.notes,
                            "display_order": item.display_order,
                        }
                        for item in (cov_version.items or [])
                    ],
                }

        if session.dag_plan_draft:
            result["dag_plan"] = {
                "plan_id": session.dag_plan_draft.plan_id,
                "title": session.dag_plan_draft.title,
                "tasks": [t.model_dump() for t in session.dag_plan_draft.tasks],
                "open_questions": session.dag_plan_draft.open_questions,
                "planning_rationale": session.dag_plan_draft.planning_rationale,
            }

        if session.plan_version_id:
            plan_version = self._plan_repo.get_version(workspace_id, session.plan_version_id)
            if plan_version:
                result["plan"] = {
                    "plan_id": plan_version.research_plan_id,
                    "plan_version_id": plan_version.plan_version_id,
                    "status": plan_version.status.value if hasattr(plan_version.status, 'value') else str(plan_version.status),
                    "content": {
                        "title": plan_version.content.title,
                        "research_question": plan_version.content.research_question,
                        "objective": plan_version.content.objective,
                    },
                }

        if session.research_run_id:
            run_data = self._get_run_summary(workspace_id, session.research_run_id)
            if run_data:
                result["research_run"] = run_data
            result["research_run_detail"] = self._get_run_detail(
                workspace_id,
                session.research_run_id,
            )

        if session.report_version_id:
            report_data = self._get_report_summary(workspace_id, session.report_version_id)
            if report_data:
                result["report"] = report_data
            result["report_detail"] = self._get_report_detail(
                workspace_id,
                session.report_version_id,
            )

        review = {}
        if session.status == ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value:
            review = {
                "type": "coverage_plan",
                "deadline_at": session.coverage_plan_review_deadline_at,
                "remaining_seconds": _remaining_seconds(
                    session.coverage_plan_review_deadline_at
                ),
                "auto_confirm": session.auto_confirm_coverage_plan,
            }
        elif session.status == ResearchSessionStatus.DAG_PLAN_REVIEW.value:
            review = {
                "type": "dag_plan",
                "deadline_at": session.dag_plan_review_deadline_at,
                "remaining_seconds": _remaining_seconds(
                    session.dag_plan_review_deadline_at
                ),
                "auto_confirm": session.auto_confirm_dag_plan,
            }
        result["review"] = review if review else None
        result["events"] = self._build_timeline_events(session)
        result["errors"] = self._build_errors(
            session,
            self._read_run_diagnostics(session.workspace_id, session.research_run_id),
        )

        return result

    def list_sessions(self, workspace_id: str, limit: int = 20) -> list[dict]:
        sessions = self._session_repo.list_by_workspace(workspace_id, limit)
        return [
            {
                "research_session_id": s.research_session_id,
                "workspace_id": s.workspace_id,
                "question": s.question,
                "title": s.title,
                "status": s.status,
                "current_stage": s.current_stage,
                "depth": s.depth,
                "review_mode": s.review_mode,
                "source_scope": s.source_scope,
                "allow_external_search": s.allow_external_search,
                "created_at": s.created_at,
                "completed_at": s.completed_at,
                "research_run_id": s.research_run_id,
                "report_version_id": s.report_version_id,
            }
            for s in sessions
        ]

    def get_active_session(self, workspace_id: str) -> dict | None:
        session = self._session_repo.find_active_by_workspace(workspace_id)
        if not session:
            return None
        return self.get_session_read_model(workspace_id, session.research_session_id)

    def _get_run_summary(self, workspace_id: str, run_id: str) -> dict | None:
        import sqlite3
        try:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT research_run_id, status, outcome, created_at, completed_at
                FROM research_runs
                WHERE research_run_id = ? AND workspace_id = ?
                """,
                (run_id, workspace_id),
            ).fetchone()
            conn.close()
            if row:
                return {
                    "research_run_id": row["research_run_id"],
                    "status": row["status"],
                    "outcome": row["outcome"],
                    "created_at": row["created_at"],
                    "completed_at": row["completed_at"],
                }
        except Exception:
            pass
        return None

    def _get_run_detail(self, workspace_id: str, run_id: str) -> dict | None:
        try:
            return self._run_view.build_detail(
                workspace_id,
                run_id,
            ).model_dump(mode="json")
        except Exception:
            return None

    def _get_report_summary(self, workspace_id: str, report_version_id: str) -> dict | None:
        import sqlite3
        try:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT report_version_id, status, version_number, created_at
                FROM report_versions
                WHERE report_version_id = ? AND workspace_id = ?
                """,
                (report_version_id, workspace_id),
            ).fetchone()
            conn.close()
            if row:
                return {
                    "report_version_id": row["report_version_id"],
                    "status": row["status"],
                    "version_number": row["version_number"],
                    "created_at": row["created_at"],
                }
        except Exception:
            pass
        return None

    def _get_report_detail(self, workspace_id: str, report_version_id: str) -> dict | None:
        try:
            return self._report_view.build_full_view(
                workspace_id,
                report_version_id,
            ).model_dump(mode="json")
        except Exception:
            return None

    def _build_errors(
        self,
        session,
        diagnostics: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        diagnostics = diagnostics or []
        if not session.error_code and not session.error_message:
            return diagnostics
        return diagnostics + [
            {
                "event_id": f"{session.research_session_id}:error",
                "event_type": "session_error",
                "stage": session.failed_stage or session.current_stage,
                "severity": "error",
                "message": session.error_message or session.error_code or "Research flow failed.",
                "payload": {
                    "error_code": session.error_code,
                    "retryable": session.retryable,
                },
                "created_at": session.updated_at,
                "source": "research_session",
            }
        ]

    def _read_run_diagnostics(
        self,
        workspace_id: str,
        run_id: str | None,
    ) -> list[dict[str, Any]]:
        if not run_id:
            return []
        with get_connection(self._db_path) as conn:
            owned = conn.execute(
                "SELECT 1 FROM research_runs WHERE workspace_id = ? AND research_run_id = ?",
                (workspace_id, run_id),
            ).fetchone()
            if owned is None:
                return []
            row = conn.execute(
                """
                SELECT trace_dir, artifact_dir, finished_at, error_code, error_message
                FROM research_attempts
                WHERE research_run_id = ?
                ORDER BY attempt_number DESC
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
        if row is None:
            return []

        created_at = row["finished_at"] or datetime.now(UTC).isoformat()
        diagnostics: list[dict[str, Any]] = []

        trace_dir = Path(row["trace_dir"]) if row["trace_dir"] else None
        if trace_dir is not None:
            dag_issues_path = trace_dir / "dag_issues.json"
            issues = self._load_json_file(dag_issues_path, [])
            if isinstance(issues, list):
                for index, issue in enumerate(issues):
                    if not isinstance(issue, dict):
                        continue
                    message = str(issue.get("message") or "").strip()
                    if not message:
                        continue
                    diagnostics.append({
                        "event_id": f"{run_id}:dag_issue:{index}",
                        "event_type": "dag_issue",
                        "stage": "research_running",
                        "severity": "error",
                        "message": message,
                        "payload": issue,
                        "created_at": created_at,
                        "source": "research_run",
                    })

        artifact_dir = Path(row["artifact_dir"]) if row["artifact_dir"] else None
        if artifact_dir is not None:
            failure_path = artifact_dir / "failure_diagnostic.json"
            failure = self._load_json_file(failure_path, {})
            if isinstance(failure, dict):
                message = str(
                    failure.get("error_message")
                    or row["error_message"]
                    or ""
                ).strip()
                if message:
                    diagnostics.append({
                        "event_id": f"{run_id}:failure_diagnostic",
                        "event_type": "failure_diagnostic",
                        "stage": str(failure.get("failure_phase") or "research_running"),
                        "severity": "error",
                        "message": message,
                        "payload": failure,
                        "created_at": str(failure.get("failed_at") or created_at),
                        "source": "research_run",
                    })

        return diagnostics

    @staticmethod
    def _load_json_file(path: Path, fallback: Any) -> Any:
        try:
            if not path.exists() or not path.is_file():
                return fallback
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return fallback

    def _build_timeline_events(self, session) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        events.append(
            {
                "event_id": f"{session.research_session_id}:created",
                "event_type": "research_session_created",
                "stage": "created",
                "severity": "info",
                "message": "Research session created.",
                "payload": {
                    "question": session.question,
                    "source_scope_mode": session.source_scope_mode,
                    "allow_external_search": session.allow_external_search,
                    "depth": session.depth,
                    "review_mode": session.review_mode,
                    "source_scope": session.source_scope,
                },
                "created_at": session.created_at,
                "source": "research_session",
            }
        )
        self._append_session_milestone_events(session, events)
        if session.research_run_id:
            events.extend(self._list_run_events(session.workspace_id, session.research_run_id))
        if session.report_version_id:
            events.extend(
                self._list_report_events(session.workspace_id, session.report_version_id)
            )
        return sorted(
            events,
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )[:80]

    @staticmethod
    def _append_session_milestone_events(session, events: list[dict[str, Any]]) -> None:
        milestones = [
            (
                session.coverage_plan_id,
                "coverage_plan_generated",
                "coverage_plan_review",
                "Coverage plan generated.",
                {"coverage_plan_id": session.coverage_plan_id},
            ),
            (
                session.plan_id,
                "dag_plan_generated",
                "dag_plan_review",
                "DAG plan generated.",
                {"plan_id": session.plan_id},
            ),
            (
                session.research_run_id,
                "research_run_started",
                "research_running",
                "Research run started.",
                {"research_run_id": session.research_run_id},
            ),
            (
                session.report_version_id,
                "report_generation_started",
                "report_generating",
                "Report generation started.",
                {"report_version_id": session.report_version_id},
            ),
        ]
        for value, event_type, stage, message, payload in milestones:
            if not value:
                continue
            events.append(
                {
                    "event_id": f"{session.research_session_id}:{event_type}",
                    "event_type": event_type,
                    "stage": stage,
                    "severity": "info",
                    "message": message,
                    "payload": payload,
                    "created_at": session.updated_at,
                    "source": "research_session",
                }
            )
        if session.completed_at:
            events.append(
                {
                    "event_id": f"{session.research_session_id}:completed",
                    "event_type": "research_session_completed",
                    "stage": "completed",
                    "severity": "success",
                    "message": "Research flow completed.",
                    "payload": {},
                    "created_at": session.completed_at,
                    "source": "research_session",
                }
            )

    def _list_run_events(self, workspace_id: str, run_id: str) -> list[dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            owned = conn.execute(
                "SELECT 1 FROM research_runs WHERE workspace_id = ? AND research_run_id = ?",
                (workspace_id, run_id),
            ).fetchone()
            if owned is None:
                return []
            rows = conn.execute(
                """
                SELECT event_id, event_type, phase, payload_json, created_at, sequence_number
                FROM research_run_events
                WHERE research_run_id = ?
                ORDER BY sequence_number DESC
                LIMIT 40
                """,
                (run_id,),
            ).fetchall()
        return [
            {
                "event_id": str(row["event_id"]),
                "event_type": str(row["event_type"]),
                "stage": row["phase"],
                "severity": self._event_severity(str(row["event_type"])),
                "message": self._event_message(str(row["event_type"])),
                "payload": _parse_json(row["payload_json"], {}),
                "created_at": row["created_at"],
                "source": "research_run",
                "sequence": row["sequence_number"],
            }
            for row in rows
        ]

    def _list_report_events(
        self, workspace_id: str, report_version_id: str
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        with get_connection(self._db_path) as conn:
            report = conn.execute(
                """
                SELECT report_version_id, status, created_at, completed_at
                FROM report_versions
                WHERE workspace_id = ? AND report_version_id = ?
                """,
                (workspace_id, report_version_id),
            ).fetchone()
            if report is None:
                return []
            events.append(
                {
                    "event_id": f"{report_version_id}:created",
                    "event_type": "report_version_created",
                    "stage": "report_generating",
                    "severity": "info",
                    "message": "Report version created.",
                    "payload": {"status": report["status"]},
                    "created_at": report["created_at"],
                    "source": "report_version",
                }
            )
            if report["completed_at"]:
                events.append(
                    {
                        "event_id": f"{report_version_id}:completed",
                        "event_type": "report_version_completed",
                        "stage": "report_processing",
                        "severity": "success",
                        "message": "Report materialized.",
                        "payload": {"status": report["status"]},
                        "created_at": report["completed_at"],
                        "source": "report_version",
                    }
                )
            artifacts = conn.execute(
                """
                SELECT artifact_id, artifact_type, created_at
                FROM report_version_artifacts
                WHERE report_version_id = ?
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (report_version_id,),
            ).fetchall()
            verifications = conn.execute(
                """
                SELECT verification_run_id, status, verifier_mode, created_at, completed_at
                FROM verification_runs
                WHERE workspace_id = ? AND report_version_id = ?
                ORDER BY created_at DESC
                LIMIT 10
                """,
                (workspace_id, report_version_id),
            ).fetchall()
        for row in artifacts:
            events.append(
                {
                    "event_id": str(row["artifact_id"]),
                    "event_type": "report_artifact_created",
                    "stage": "report_processing",
                    "severity": "info",
                    "message": f"Report artifact created: {row['artifact_type']}.",
                    "payload": {"artifact_type": row["artifact_type"]},
                    "created_at": row["created_at"],
                    "source": "report_version",
                }
            )
        for row in verifications:
            event_type = (
                "verification_completed" if row["completed_at"] else "verification_started"
            )
            events.append(
                {
                    "event_id": str(row["verification_run_id"]),
                    "event_type": event_type,
                    "stage": "verifier",
                    "severity": self._event_severity(str(row["status"])),
                    "message": f"Verifier {row['verifier_mode']} is {row['status']}.",
                    "payload": {
                        "verification_run_id": row["verification_run_id"],
                        "status": row["status"],
                        "verifier_mode": row["verifier_mode"],
                    },
                    "created_at": row["completed_at"] or row["created_at"],
                    "source": "verifier",
                }
            )
        return events

    @staticmethod
    def _event_severity(event_type: str) -> str:
        normalized = event_type.lower()
        if "fail" in normalized or "error" in normalized:
            return "error"
        if "complete" in normalized or "success" in normalized:
            return "success"
        if "cancel" in normalized:
            return "warning"
        return "info"

    @staticmethod
    def _event_message(event_type: str) -> str:
        return event_type.replace("_", " ").strip().capitalize() + "."
