"""Dashboard service — aggregate workspace overview."""

from __future__ import annotations

import logging
from datetime import datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.domain.errors import (
    workspace_deleted,
    workspace_not_found,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ActiveJobView,
    ConversationSummary,
    HistoryTimelineItem,
    ReportSummary,
    ResearchSummary,
    SourceSummary,
    VerificationSummary,
    WorkspaceDashboardView,
    WorkspaceSummary,
)

logger = logging.getLogger(__name__)


class DashboardService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def build_dashboard(self, workspace_id: str) -> WorkspaceDashboardView:
        with get_connection(self._db_path) as conn:
            conn.row_factory = None  # use default tuple row
            ws = self._get_workspace(workspace_id, conn)
            source = self._get_source_summary(workspace_id, conn)
            conv = self._get_conversation_summary(workspace_id, conn)
            research = self._get_research_summary(workspace_id, conn)
            report = self._get_report_summary(workspace_id, conn)
            verif = self._get_verification_summary(workspace_id, conn)
            jobs = self._get_active_jobs(workspace_id, conn)
            activity = self._get_recent_activity(workspace_id, conn)
        return WorkspaceDashboardView(
            workspace=ws,
            source_summary=source,
            conversation_summary=conv,
            research_summary=research,
            report_summary=report,
            verification_summary=verif,
            active_jobs=jobs,
            recent_activity=activity,
        )

    # ------------------------------------------------------------------
    # workspace
    # ------------------------------------------------------------------
    def _get_workspace(self, workspace_id: str, conn) -> WorkspaceSummary:
        row = conn.execute(
            "SELECT workspace_id, title, slug, status, created_at, updated_at "
            "FROM workspaces WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        if row is None:
            raise workspace_not_found()
        if row[3] in ("deleted", "archived"):
            raise workspace_deleted()
        return WorkspaceSummary(
            workspace_id=row[0],
            title=row[1],
            slug=row[2],
            status=row[3],
            created_at=datetime.fromisoformat(row[4]),
            updated_at=datetime.fromisoformat(row[5]),
        )

    # ------------------------------------------------------------------
    # source
    # ------------------------------------------------------------------
    def _get_source_summary(self, workspace_id: str, conn) -> SourceSummary:
        conn.row_factory = None
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN business_status='active' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN ingestion_status='ready' THEN 1 ELSE 0 END), "
            "COALESCE(SUM(CAST(chunk_count AS INTEGER)), 0) "
            "FROM workspace_sources WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        return SourceSummary(
            total=row[0] or 0,
            active=row[1] or 0,
            ready=row[2] or 0,
            total_chunks=row[3] or 0,
        )

    # ------------------------------------------------------------------
    # conversation
    # ------------------------------------------------------------------
    def _get_conversation_summary(self, workspace_id: str, conn) -> ConversationSummary:
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) "
            "FROM conversations WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        return ConversationSummary(total=row[0] or 0, active=row[1] or 0)

    # ------------------------------------------------------------------
    # research run
    # ------------------------------------------------------------------
    def _get_research_summary(self, workspace_id: str, conn) -> ResearchSummary:
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='running' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END) "
            "FROM research_runs WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        return ResearchSummary(
            total_runs=row[0] or 0,
            completed=row[1] or 0,
            running=row[2] or 0,
            failed=row[3] or 0,
            queued=row[4] or 0,
        )

    # ------------------------------------------------------------------
    # report
    # ------------------------------------------------------------------
    def _get_report_summary(self, workspace_id: str, conn) -> ReportSummary:
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) "
            "FROM report_versions WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        latest = conn.execute(
            "SELECT report_version_id FROM report_versions "
            "WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 1",
            (workspace_id,),
        ).fetchone()
        return ReportSummary(
            total=row[0] or 0,
            completed=row[1] or 0,
            failed=row[2] or 0,
            latest_report_id=latest[0] if latest else None,
        )

    # ------------------------------------------------------------------
    # verification
    # ------------------------------------------------------------------
    def _get_verification_summary(self, workspace_id: str, conn) -> VerificationSummary:
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) "
            "FROM verification_runs WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        frow = conn.execute(
            "SELECT SUM(CASE WHEN severity='error' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN severity='warning' THEN 1 ELSE 0 END) "
            "FROM verification_findings vf "
            "JOIN verification_runs vr ON vr.verification_run_id = vf.verification_run_id "
            "WHERE vr.workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        return VerificationSummary(
            total=row[0] or 0,
            completed=row[1] or 0,
            errors=frow[0] or 0 if frow else 0,
            warnings=frow[1] or 0 if frow else 0,
        )

    # ------------------------------------------------------------------
    # active jobs
    # ------------------------------------------------------------------
    def _get_active_jobs(self, workspace_id: str, conn) -> list[ActiveJobView]:
        jobs: list[ActiveJobView] = []

        # Ingestion jobs (join through workspace_sources)
        for r in conn.execute(
            "SELECT ij.ingestion_job_id, ij.status, ij.created_at "
            "FROM ingestion_jobs ij "
            "JOIN workspace_sources ws ON ws.workspace_source_id = ij.workspace_source_id "
            "WHERE ws.workspace_id = ? AND ij.status IN ('queued','running') "
            "ORDER BY ij.created_at DESC LIMIT 10",
            (workspace_id,),
        ).fetchall():
            jobs.append(ActiveJobView(
                job_type="ingestion", job_id=r[0], status=r[1],
                title="Ingestion", created_at=datetime.fromisoformat(r[2]),
            ))

        # Research runs
        for r in conn.execute(
            "SELECT research_run_id, status, created_at "
            "FROM research_runs WHERE workspace_id = ? AND status IN ('queued','running') "
            "ORDER BY created_at DESC LIMIT 10",
            (workspace_id,),
        ).fetchall():
            jobs.append(ActiveJobView(
                job_type="research_run", job_id=r[0], status=r[1],
                title=f"Run {r[0][:12]}", created_at=datetime.fromisoformat(r[2]),
            ))

        # Report versions
        for r in conn.execute(
            "SELECT report_version_id, status, created_at "
            "FROM report_versions WHERE workspace_id = ? AND status IN ('queued','running') "
            "ORDER BY created_at DESC LIMIT 10",
            (workspace_id,),
        ).fetchall():
            jobs.append(ActiveJobView(
                job_type="report_version", job_id=r[0], status=r[1],
                title=f"Report {r[0][:12]}", created_at=datetime.fromisoformat(r[2]),
            ))

        # Verifications
        for r in conn.execute(
            "SELECT verification_run_id, status, created_at "
            "FROM verification_runs WHERE workspace_id = ? AND status IN ('queued','running') "
            "ORDER BY created_at DESC LIMIT 10",
            (workspace_id,),
        ).fetchall():
            jobs.append(ActiveJobView(
                job_type="verification", job_id=r[0], status=r[1],
                title=f"Verification {r[0][:12]}", created_at=datetime.fromisoformat(r[2]),
            ))

        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return jobs[:50]

    # ------------------------------------------------------------------
    # recent activity
    # ------------------------------------------------------------------
    def _get_recent_activity(self, workspace_id: str, conn) -> list[HistoryTimelineItem]:  # noqa: C901
        items: list[HistoryTimelineItem] = []
        ws_prefix = f"/workspaces/{workspace_id}"

        # research runs
        for r in conn.execute(
            "SELECT research_run_id, status, created_at, updated_at "
            "FROM research_runs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall():
            items.append(HistoryTimelineItem(
                item_id=r[0], item_type="research_run", title=f"Run {r[0][:12]}",
                status=r[1], created_at=datetime.fromisoformat(r[2]),
                updated_at=datetime.fromisoformat(r[3]) if r[3] else None,
                target_url=f"{ws_prefix}/runs/{r[0]}",
            ))

        # report versions
        for r in conn.execute(
            "SELECT report_version_id, status, created_at, completed_at "
            "FROM report_versions WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall():
            items.append(HistoryTimelineItem(
                item_id=r[0], item_type="report_version",
                title=f"Report v{workspace_id[:6]}",
                status=r[1], created_at=datetime.fromisoformat(r[2]),
                updated_at=datetime.fromisoformat(r[3]) if r[3] else None,
                target_url=f"{ws_prefix}/reports/{r[0]}",
            ))

        # verification runs
        for r in conn.execute(
            "SELECT verification_run_id, status, created_at, completed_at "
            "FROM verification_runs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall():
            items.append(HistoryTimelineItem(
                item_id=r[0], item_type="verification_run",
                title=f"Verification {r[0][:12]}",
                status=r[1], created_at=datetime.fromisoformat(r[2]),
                updated_at=datetime.fromisoformat(r[3]) if r[3] else None,
                target_url=f"{ws_prefix}/verifications/{r[0]}",
            ))

        # conversations
        for r in conn.execute(
            "SELECT conversation_id, status, created_at, updated_at "
            "FROM conversations WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20",
            (workspace_id,),
        ).fetchall():
            items.append(HistoryTimelineItem(
                item_id=r[0], item_type="conversation",
                title=f"Conversation {r[0][:12]}",
                status=r[1], created_at=datetime.fromisoformat(r[2]),
                updated_at=datetime.fromisoformat(r[3]) if r[3] else None,
                target_url=f"{ws_prefix}/conversations/{r[0]}",
            ))

        items.sort(key=lambda i: i.created_at, reverse=True)
        return items[:50]
