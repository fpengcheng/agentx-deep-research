"""Verification view service — aggregate verification runs for frontend."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    AUDIT_ARTIFACT_FILES,
    ResearchRunViewService,
    _table_exists,
)
from open_deep_research_app.ui_read_models.domain.errors import cross_workspace_rejected
from open_deep_research_app.ui_read_models.domain.models import (
    AuditArtifactView,
    VerificationDetailView,
    VerificationListView,
    VerificationRunSummaryView,
)


class VerificationViewService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def build_list(self, workspace_id: str) -> VerificationListView:
        with get_connection(self._db_path) as conn:
            ws = conn.execute("SELECT status FROM workspaces WHERE workspace_id = ?", (workspace_id,)).fetchone()
            if ws is None or ws[0] in ("deleted", "archived"):
                raise cross_workspace_rejected()
            if _table_exists(conn, "research_sessions"):
                session_select = "rs.research_session_id, rs.question, "
                session_join = (
                    "LEFT JOIN research_sessions rs "
                    "ON rs.report_version_id = rv.report_version_id "
                )
            else:
                session_select = "NULL AS research_session_id, NULL AS question, "
                session_join = ""
            rows = conn.execute(
                "SELECT vr.verification_run_id, vr.workspace_id, vr.report_version_id, "
                f"rv.status AS report_status, rv.root_run_id, {session_select}"
                "vr.status, vr.verifier_mode, vr.created_at, vr.completed_at, "
                "COALESCE((SELECT COUNT(*) FROM verification_findings vf WHERE vf.verification_run_id = vr.verification_run_id), 0) AS fc "
                "FROM verification_runs vr "
                "LEFT JOIN report_versions rv ON rv.report_version_id = vr.report_version_id "
                f"{session_join}"
                "WHERE vr.workspace_id = ? ORDER BY vr.created_at DESC LIMIT 100",
                (workspace_id,),
            ).fetchall()
            runs = []
            for r in rows:
                row = conn.execute(
                    "SELECT SUM(CASE WHEN severity='error' THEN 1 ELSE 0 END), "
                    "SUM(CASE WHEN severity='warning' THEN 1 ELSE 0 END) "
                    "FROM verification_findings WHERE verification_run_id = ?",
                    (r[0],),
                ).fetchone()
                runs.append(VerificationRunSummaryView(
                    verification_run_id=str(r["verification_run_id"]),
                    workspace_id=str(r["workspace_id"]) if r["workspace_id"] else None,
                    report_version_id=str(r["report_version_id"]) if r["report_version_id"] else None,
                    report_status=str(r["report_status"]) if r["report_status"] else None,
                    root_run_id=str(r["root_run_id"]) if r["root_run_id"] else None,
                    research_session_id=str(r["research_session_id"]) if r["research_session_id"] else None,
                    research_session_question=str(r["question"]) if r["question"] else None,
                    status=str(r["status"]),
                    verifier_mode=str(r["verifier_mode"]) if r["verifier_mode"] else None,
                    finding_count=int(r["fc"]) if r["fc"] else 0,
                    error_count=int(row[0]) if row and row[0] else 0,
                    warning_count=int(row[1]) if row and row[1] else 0,
                    created_at=datetime.fromisoformat(r["created_at"]) if r["created_at"] else datetime.now(),
                    completed_at=datetime.fromisoformat(r["completed_at"]) if r["completed_at"] else None,
                ))
        return VerificationListView(workspace_id=workspace_id, verification_runs=runs)

    def build_detail(self, workspace_id: str, verification_run_id: str) -> VerificationDetailView:
        with get_connection(self._db_path) as conn:
            if _table_exists(conn, "research_sessions"):
                session_select = "rs.research_session_id, rs.question, "
                session_join = (
                    "LEFT JOIN research_sessions rs "
                    "ON rs.report_version_id = rv.report_version_id "
                )
            else:
                session_select = "NULL AS research_session_id, NULL AS question, "
                session_join = ""
            row = conn.execute(
                "SELECT vr.verification_run_id, vr.workspace_id, vr.report_version_id, "
                f"rv.status AS report_status, rv.root_run_id, {session_select}"
                "vr.status, vr.verifier_mode, vr.created_at, vr.completed_at, "
                "COALESCE((SELECT COUNT(*) FROM verification_findings vf WHERE vf.verification_run_id=vr.verification_run_id),0) "
                "AS finding_count "
                "FROM verification_runs vr "
                "LEFT JOIN report_versions rv ON rv.report_version_id = vr.report_version_id "
                f"{session_join}"
                "WHERE vr.verification_run_id=?",
                (verification_run_id,),
            ).fetchone()
            if not row or row["workspace_id"] != workspace_id:
                raise cross_workspace_rejected()
            run = VerificationRunSummaryView(
                verification_run_id=str(row["verification_run_id"]),
                workspace_id=str(row["workspace_id"]) if row["workspace_id"] else None,
                report_version_id=str(row["report_version_id"]) if row["report_version_id"] else None,
                report_status=str(row["report_status"]) if row["report_status"] else None,
                root_run_id=str(row["root_run_id"]) if row["root_run_id"] else None,
                research_session_id=str(row["research_session_id"]) if row["research_session_id"] else None,
                research_session_question=str(row["question"]) if row["question"] else None,
                status=str(row["status"]),
                verifier_mode=str(row["verifier_mode"]) if row["verifier_mode"] else None,
                finding_count=int(row["finding_count"]) if row["finding_count"] else 0,
                created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
                completed_at=datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None,
            )
            frows = conn.execute(
                "SELECT finding_id, severity, finding_type, message, subject_type, subject_ref, "
                "coverage_ids_json, citation_refs_json, evidence_refs_json, metadata_json, created_at "
                "FROM verification_findings WHERE verification_run_id = ? ORDER BY created_at DESC LIMIT 100",
                (verification_run_id,),
            ).fetchall()
            findings = []
            for f in frows:
                findings.append({
                    "finding_id": str(f[0]), "severity": str(f[1]), "finding_type": str(f[2]),
                    "message": str(f[3]), "subject_type": str(f[4]), "subject_ref": str(f[5]),
                    "created_at": str(f[10]) if f[10] else "",
                })
            audit = self._get_audit_artifacts(
                workspace_id,
                verification_run_id,
                run.report_version_id,
                run.root_run_id,
                conn,
            )
        return VerificationDetailView(verification_run=run, findings=findings, audit=audit)

    def _get_audit_artifacts(
        self,
        workspace_id: str,
        verification_run_id: str,
        report_version_id: str | None,
        root_run_id: str | None,
        conn,
    ) -> dict[str, AuditArtifactView]:
        row = None
        if report_version_id:
            row = conn.execute(
                "SELECT ra.trace_dir, ra.artifact_dir "
                "FROM report_version_sources rvs "
                "JOIN research_attempts ra ON ra.attempt_id = rvs.attempt_id "
                "WHERE rvs.report_version_id = ? "
                "ORDER BY rvs.selection_order ASC, ra.attempt_number DESC LIMIT 1",
                (report_version_id,),
            ).fetchone()
        if row is None and root_run_id:
            row = conn.execute(
                "SELECT trace_dir, artifact_dir FROM research_attempts "
                "WHERE research_run_id = ? ORDER BY attempt_number DESC LIMIT 1",
                (root_run_id,),
            ).fetchone()

        trace_dir = Path(row[0]) if row and row[0] else None
        artifact_dir = Path(row[1]) if row and row[1] else None
        result: dict[str, AuditArtifactView] = {}
        for key, filename in AUDIT_ARTIFACT_FILES.items():
            candidates = []
            if trace_dir is not None:
                candidates.append(trace_dir / filename)
            if artifact_dir is not None:
                candidates.append(artifact_dir / filename)
            result[key] = ResearchRunViewService._read_audit_artifact(
                filename,
                candidates,
            )
            if result[key].status == "present":
                result[
                    key
                ].raw_url = (
                    f"/api/workspaces/{workspace_id}/ui/verifications/{verification_run_id}"
                    f"/audit-artifacts/{key}"
                )
        return result
