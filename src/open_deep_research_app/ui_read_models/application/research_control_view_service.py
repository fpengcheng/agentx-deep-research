"""Research Control view service — aggregate Plan/Coverage status for frontend."""

from __future__ import annotations

import json
from datetime import datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.domain.errors import cross_workspace_rejected
from open_deep_research_app.ui_read_models.domain.models import (
    CoverageSummaryView,
    DAGPlanSummaryView,
    ResearchControlSourceSummary,
    ResearchControlView,
    ResearchControlWarningView,
    ResearchPlanSummaryView,
    SnapshotSummaryView,
)


class ResearchControlViewService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def build_view(self, workspace_id: str) -> ResearchControlView:
        with get_connection(self._db_path) as conn:
            ws_row = conn.execute(
                "SELECT status FROM workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
            if ws_row is None:
                from open_deep_research_app.core.errors import AppError
                raise AppError(code="UI_WORKSPACE_NOT_FOUND", message="Workspace not found.", status_code=404)
            if ws_row[0] in ("deleted", "archived"):
                raise cross_workspace_rejected()

            plans = self._list_plans(workspace_id, conn)
            active_plan = plans[0] if plans else None
            coverages = self._list_coverages(workspace_id, conn)
            active_coverage = coverages[0] if coverages else None
            dag_plans = self._list_dag_plans(workspace_id, conn)
            active_dag_plan = dag_plans[0] if dag_plans else None
            source_summary = self._get_source_summary(workspace_id, conn)
            snapshot = self._get_snapshot(workspace_id, conn)
            warnings = self._build_warnings(active_plan, active_coverage, source_summary)

        return ResearchControlView(
            workspace_id=workspace_id,
            active_plan=active_plan,
            plan_versions=plans,
            active_coverage=active_coverage,
            coverage_versions=coverages,
            active_dag_plan=active_dag_plan,
            dag_plan_versions=dag_plans,
            source_summary=source_summary,
            snapshot_summary=snapshot,
            warnings=warnings,
        )

    def _list_plans(self, workspace_id: str, conn) -> list[ResearchPlanSummaryView]:
        rows = conn.execute(
            "SELECT rp.research_plan_id, rpv.content_json, rpv.status, rpv.version_number, "
            "rpv.plan_version_id, rpv.content_hash, rs.research_session_id, rs.question, "
            "rpv.created_at, rpv.updated_at, rpv.confirmed_at "
            "FROM research_plans rp "
            "JOIN research_plan_versions rpv ON rpv.research_plan_id = rp.research_plan_id "
            "LEFT JOIN research_sessions rs ON rs.plan_id = rp.research_plan_id "
            "WHERE rp.workspace_id = ? "
            "ORDER BY rpv.created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall()
        result: list[ResearchPlanSummaryView] = []
        for r in rows:
            title = ""
            try:
                content = json.loads(str(r[1])) if r[1] else {}
                title = str(content.get("title", ""))
            except (json.JSONDecodeError, TypeError):
                pass
            result.append(ResearchPlanSummaryView(
                plan_id=str(r[0]),
                title=title or None,
                research_session_id=str(r[6]) if r[6] else None,
                research_session_question=str(r[7]) if r[7] else None,
                status=str(r[2]),
                version=int(r[3] or 0) if r[3] else None,
                version_id=str(r[4]) if r[4] else None,
                content_hash=str(r[5]) if r[5] else None,
                created_at=datetime.fromisoformat(r[8]) if r[8] else datetime.now(),
                updated_at=datetime.fromisoformat(r[9]) if r[9] else None,
                confirmed_at=datetime.fromisoformat(r[10]) if r[10] else None,
                is_active=(not result or r[0] == result[0].plan_id),
            ))
        return result

    def _list_coverages(self, workspace_id: str, conn) -> list[CoverageSummaryView]:
        rows = conn.execute(
            "SELECT cp.coverage_plan_id, cp.research_plan_id, "
            "cpv.status, cpv.version_number, cpv.coverage_version_id, cpv.content_hash, "
            "rs.research_session_id, rs.question, "
            "cpv.created_at, cpv.updated_at, cpv.confirmed_at, cp.latest_version_number "
            "FROM coverage_plans cp "
            "JOIN coverage_plan_versions cpv ON cpv.coverage_plan_id = cp.coverage_plan_id "
            "JOIN research_plans rp ON rp.research_plan_id = cp.research_plan_id "
            "LEFT JOIN research_sessions rs ON rs.coverage_plan_id = cp.coverage_plan_id "
            "WHERE rp.workspace_id = ? "
            "ORDER BY cpv.created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall()
        result: list[CoverageSummaryView] = []
        for r in rows:
            item_count = self._count_coverage_items(str(r[0]), conn)
            result.append(CoverageSummaryView(
                coverage_id=str(r[0]),
                plan_id=str(r[1]) if r[1] else None,
                research_session_id=str(r[6]) if r[6] else None,
                research_session_question=str(r[7]) if r[7] else None,
                status=str(r[2]),
                version=int(r[3] or 0) if r[3] else None,
                version_id=str(r[4]) if r[4] else None,
                content_hash=str(r[5]) if r[5] else None,
                item_count=item_count,
                created_at=datetime.fromisoformat(r[8]) if r[8] else datetime.now(),
                updated_at=datetime.fromisoformat(r[9]) if r[9] else None,
                confirmed_at=datetime.fromisoformat(r[10]) if r[10] else None,
                is_active=(not result or r[0] == result[0].coverage_id),
            ))
        return result

    def _list_dag_plans(self, workspace_id: str, conn) -> list[DAGPlanSummaryView]:
        rows = conn.execute(
            """
            SELECT research_session_id, question, status, dag_plan_draft_json,
                   dag_plan_review_deadline_at, auto_confirm_dag_plan,
                   research_run_id, report_version_id, created_at, updated_at
            FROM research_sessions
            WHERE workspace_id = ? AND dag_plan_draft_json IS NOT NULL
            ORDER BY updated_at DESC, created_at DESC
            LIMIT 20
            """,
            (workspace_id,),
        ).fetchall()
        result: list[DAGPlanSummaryView] = []
        for row in rows:
            draft: dict = {}
            try:
                draft = json.loads(str(row["dag_plan_draft_json"] or "{}"))
            except (json.JSONDecodeError, TypeError):
                draft = {}
            tasks = draft.get("tasks") if isinstance(draft, dict) else []
            status = str(row["status"] or "")
            confirmed_at = row["updated_at"] if status not in {"dag_plan_review", "dag_plan_generating"} else None
            result.append(DAGPlanSummaryView(
                dag_plan_id=str(draft.get("plan_id") or f"dag:{row['research_session_id']}"),
                title=str(draft.get("title") or "DAG Plan"),
                research_session_id=str(row["research_session_id"]),
                research_session_question=str(row["question"]) if row["question"] else None,
                status=status,
                task_count=len(tasks) if isinstance(tasks, list) else 0,
                auto_confirm=bool(row["auto_confirm_dag_plan"]),
                review_deadline_at=(
                    datetime.fromisoformat(row["dag_plan_review_deadline_at"])
                    if row["dag_plan_review_deadline_at"]
                    else None
                ),
                research_run_id=str(row["research_run_id"]) if row["research_run_id"] else None,
                report_version_id=str(row["report_version_id"]) if row["report_version_id"] else None,
                created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
                updated_at=datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None,
                confirmed_at=datetime.fromisoformat(confirmed_at) if confirmed_at else None,
                is_active=(len(result) == 0),
            ))
        return result

    @staticmethod
    def _count_coverage_items(coverage_id: str, conn) -> int:
        row = conn.execute(
            "SELECT COUNT(*) FROM coverage_items WHERE coverage_version_id IN "
            "(SELECT coverage_version_id FROM coverage_plan_versions WHERE coverage_plan_id = ?)",
            (coverage_id,),
        ).fetchone()
        return int(row[0] or 0) if row else 0

    def _get_source_summary(self, workspace_id: str, conn) -> ResearchControlSourceSummary:
        row = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN ingestion_status='ready' THEN 1 ELSE 0 END) "
            "FROM workspace_sources WHERE workspace_id = ? AND business_status='active'",
            (workspace_id,),
        ).fetchone()
        total = int(row[0] or 0) if row else 0
        ready = int(row[1] or 0) if row else 0
        return ResearchControlSourceSummary(
            total_sources=total,
            ready_sources=ready,
            selected_sources=ready,
            has_ready_sources=ready > 0,
        )

    def _get_snapshot(self, workspace_id: str, conn) -> SnapshotSummaryView | None:
        row = conn.execute(
            "SELECT snapshot_id, plan_version_id, coverage_version_id, created_at "
            "FROM research_input_snapshots WHERE workspace_id = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (workspace_id,),
        ).fetchone()
        if not row:
            return None
        return SnapshotSummaryView(
            snapshot_id=str(row[0]),
            plan_id=str(row[1]) if row[1] else None,
            coverage_id=str(row[2]) if row[2] else None,
            status="ready",
            compiled_at=datetime.fromisoformat(row[3]) if row[3] else None,
            can_start_research_run=True,
        )

    @staticmethod
    def _build_warnings(plan, coverage, sources) -> list[ResearchControlWarningView]:
        warnings: list[ResearchControlWarningView] = []
        if not sources.has_ready_sources:
            warnings.append(ResearchControlWarningView(
                code="NO_READY_SOURCES",
                message="No ready sources. Add and ingest sources before confirming a research plan.",
                severity="warning",
            ))
        if plan and plan.status == "stale":
            warnings.append(ResearchControlWarningView(
                code="PLAN_STALE",
                message="Plan is stale. Please review and confirm again.",
                severity="warning",
            ))
        if coverage and coverage.status == "stale":
            warnings.append(ResearchControlWarningView(
                code="COVERAGE_STALE",
                message="Coverage is stale. Please review and confirm again.",
                severity="warning",
            ))
        return warnings
