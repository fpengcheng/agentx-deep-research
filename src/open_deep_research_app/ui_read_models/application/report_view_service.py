"""Report version view service — full report aggregation for frontend."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    AUDIT_ARTIFACT_FILES,
    ResearchRunViewService,
    _table_exists,
)
from open_deep_research_app.ui_read_models.domain.errors import (
    cross_workspace_rejected,
    report_not_found,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ArtifactContractView,
    AuditArtifactView,
    CompositeCitationMapView,
    CompositeCoverageSummary,
    CoverageTraceItemView,
    EvidenceSummary,
    ReportBaselineSnapshotView,
    ReportCitationGraphItemView,
    ReportClaimGraphItemView,
    ReportFollowupContextSummary,
    ReportHeaderSummary,
    ReportSourceRunView,
    ReportVersionFullView,
    ReportVersionListView,
    ReportVersionSummary,
    VerificationRunSummary,
)

logger = logging.getLogger(__name__)


def _as_int(value: object) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _audit_summary(
    audit: dict[str, AuditArtifactView],
    key: str,
) -> dict:
    view = audit.get(key)
    if view and view.status == "present":
        return view.summary
    return {}


class ReportViewService:
    def __init__(self, db_path: str | Path | None = None):
        self._db_path = Path(db_path) if db_path is not None else None

    def _ensure_workspace(self, workspace_id: str, report_version_id: str, conn) -> None:
        row = conn.execute(
            "SELECT workspace_id FROM report_versions WHERE report_version_id = ?",
            (report_version_id,),
        ).fetchone()
        if row is None:
            raise report_not_found()
        if row[0] != workspace_id:
            raise cross_workspace_rejected()

    def list_reports(self, workspace_id: str) -> ReportVersionListView:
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
            rows = conn.execute(
                "SELECT rv.report_version_id, rv.version_number, rv.status, "
                f"rv.source_set_checksum, {session_select}"
                "rv.created_at, rv.completed_at "
                "FROM report_versions rv "
                f"{session_join}"
                "WHERE rv.workspace_id = ? "
                "ORDER BY rv.created_at DESC LIMIT 100",
                (workspace_id,),
            ).fetchall()
        items = [
            ReportVersionSummary(
                report_version_id=r[0],
                version_number=r[1],
                status=r[2],
                source_set_checksum=r[3],
                research_session_id=r[4],
                research_session_question=r[5],
                created_at=datetime.fromisoformat(r[6]),
                completed_at=datetime.fromisoformat(r[7]) if r[7] else None,
            )
            for r in rows
        ]
        return ReportVersionListView(items=items)

    def build_full_view(self, workspace_id: str, report_version_id: str) -> ReportVersionFullView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, report_version_id, conn)

            rv = self._get_report_version(report_version_id, conn)
            report_text = self._get_report_text(report_version_id, conn)
            citation_map = self._get_citation_map(report_version_id, conn)
            source_runs = self._get_source_runs(report_version_id, conn)
            coverage = self._get_coverage_summary(report_version_id, conn)
            coverage_items = self._get_coverage_items(report_version_id, conn)
            evidence = self._get_evidence_summary(report_version_id, conn)
            contexts = self._get_followup_contexts(report_version_id, conn)
            verifications = self._get_verifications(report_version_id, conn)
            audit = self._get_audit_artifacts(workspace_id, report_version_id, conn)
            baseline_snapshot = self._get_baseline_snapshot(
                report_version_id, conn
            )
            root_run_id = self._get_root_run_id(report_version_id, conn)
            artifact_contract = self._get_artifact_contract(
                workspace_id, report_version_id, root_run_id, conn
            )
            claim_graph_items = self._get_claim_graph_items(report_version_id, conn)
            citation_graph_items = self._get_citation_graph_items(
                report_version_id, conn
            )
            header_summary = self._build_header_summary(
                report_version=rv,
                citation_map=citation_map,
                coverage=coverage,
                verifications=verifications,
                audit=audit,
                baseline_snapshot=baseline_snapshot,
                artifact_contract=artifact_contract,
                claim_graph_items=claim_graph_items,
                citation_graph_items=citation_graph_items,
            )

        return ReportVersionFullView(
            report_version=rv,
            header_summary=header_summary,
            final_report=report_text,
            citation_map=citation_map,
            source_runs=source_runs,
            coverage_summary=coverage,
            coverage_items=coverage_items,
            evidence_summary=evidence,
            followup_contexts=contexts,
            verification_runs=verifications,
            audit=audit,
            baseline_snapshot=baseline_snapshot,
            artifact_contract=artifact_contract,
            claim_graph_items=claim_graph_items,
            citation_graph_items=citation_graph_items,
        )

    @staticmethod
    def _build_header_summary(
        *,
        report_version: ReportVersionSummary,
        citation_map: CompositeCitationMapView | None,
        coverage: CompositeCoverageSummary,
        verifications: list[VerificationRunSummary],
        audit: dict[str, AuditArtifactView],
        baseline_snapshot: ReportBaselineSnapshotView | None = None,
        artifact_contract: ArtifactContractView | None = None,
        claim_graph_items: list[ReportClaimGraphItemView] | None = None,
        citation_graph_items: list[ReportCitationGraphItemView] | None = None,
    ) -> ReportHeaderSummary:
        canonical = _audit_summary(audit, "canonical_effective_config")
        budget_summary = _audit_summary(audit, "budget_trace")
        warnings: list[str] = []
        if coverage.weak:
            warnings.append(f"{coverage.weak} weak coverage")
        if coverage.missing:
            warnings.append(f"{coverage.missing} missing coverage")
        if coverage.pending:
            warnings.append(f"{coverage.pending} pending coverage")
        finding_count = sum(v.finding_count for v in verifications)
        if finding_count:
            warnings.append(f"{finding_count} verifier finding")
        citation_summary = _audit_summary(audit, "citation_render_trace")
        invalid_citations = _as_int(citation_summary.get("invalid_citation_marker_count"))
        if invalid_citations:
            warnings.append(f"{invalid_citations} invalid citation")
        provider_error_summary = _audit_summary(audit, "provider_error_trace")
        provider_errors = _as_int(
            provider_error_summary.get("error_count")
            or provider_error_summary.get("item_count")
        )
        if provider_errors:
            warnings.append(f"{provider_errors} provider error")
        fallback_summary = _audit_summary(audit, "fallback_trace")
        fallback_count = _as_int(
            fallback_summary.get("fallback_count")
            or fallback_summary.get("item_count")
        )
        if fallback_count:
            warnings.append(f"{fallback_count} fallback")

        depth = canonical.get("depth")
        review_mode = canonical.get("review_mode")
        source_scope = canonical.get("source_scope")
        red_blue_mode = canonical.get("red_blue_mode")
        max_dag_tasks = budget_summary.get("max_dag_tasks")
        if max_dag_tasks is None:
            runtime_budgets = canonical.get("runtime_budgets")
            if isinstance(runtime_budgets, dict):
                max_dag_tasks = runtime_budgets.get("max_dag_tasks")

        label_parts = [
            str(depth or "unknown"),
            str(review_mode or "unknown"),
            str(source_scope or "unknown"),
        ]
        if max_dag_tasks is not None:
            label_parts.append(f"{max_dag_tasks} DAG tasks")
        label_parts.append(f"{citation_map.citation_count if citation_map else 0} citations")
        label_parts.append(f"{len(warnings)} warnings")

        return ReportHeaderSummary(
            status=report_version.status,
            depth=str(depth) if depth is not None else None,
            review_mode=str(review_mode) if review_mode is not None else None,
            source_scope=str(source_scope) if source_scope is not None else None,
            red_blue_mode=(
                str(red_blue_mode) if red_blue_mode is not None else None
            ),
            rag_profile=(
                str(canonical.get("rag_profile"))
                if canonical.get("rag_profile") is not None
                else None
            ),
            max_dag_tasks=int(max_dag_tasks) if max_dag_tasks is not None else None,
            citation_count=citation_map.citation_count if citation_map else 0,
            warning_count=len(warnings),
            warning_labels=warnings,
            baseline_status=(
                baseline_snapshot.status if baseline_snapshot is not None else None
            ),
            artifact_contract_status=(
                artifact_contract.status if artifact_contract is not None else None
            ),
            claim_graph_status=(
                "complete"
                if claim_graph_items
                and any(item.resolution_status != "artifact_missing" for item in claim_graph_items)
                else None
            ),
            citation_graph_status=(
                "complete"
                if citation_graph_items
                and any(item.resolution_status != "artifact_missing" for item in citation_graph_items)
                else None
            ),
            label=" · ".join(label_parts),
        )

    def _get_report_version(self, rv_id: str, conn) -> ReportVersionSummary:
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
            "SELECT rv.report_version_id, rv.version_number, rv.status, "
            f"rv.source_set_checksum, {session_select}"
            "rv.created_at, rv.completed_at "
            "FROM report_versions rv "
            f"{session_join}"
            "WHERE rv.report_version_id = ?",
            (rv_id,),
        ).fetchone()
        return ReportVersionSummary(
            report_version_id=row[0],
            version_number=row[1],
            status=row[2],
            source_set_checksum=row[3],
            research_session_id=row[4],
            research_session_question=row[5],
            created_at=datetime.fromisoformat(row[6]),
            completed_at=datetime.fromisoformat(row[7]) if row[7] else None,
        )

    def _get_root_run_id(self, rv_id: str, conn) -> str:
        row = conn.execute(
            "SELECT root_run_id FROM report_versions WHERE report_version_id = ?",
            (rv_id,),
        ).fetchone()
        return str(row[0]) if row and row[0] else ""

    def _get_report_text(self, rv_id: str, conn) -> str | None:
        row = conn.execute(
            "SELECT content_text FROM report_version_artifacts "
            "WHERE report_version_id = ? AND artifact_type = 'final_report' "
            "ORDER BY created_at DESC LIMIT 1",
            (rv_id,),
        ).fetchone()
        return row[0] if row else None

    def _get_citation_map(self, rv_id: str, conn) -> CompositeCitationMapView | None:
        row = conn.execute(
            "SELECT content_json FROM report_version_artifacts "
            "WHERE report_version_id = ? AND artifact_type = 'citation_map' "
            "ORDER BY created_at DESC LIMIT 1",
            (rv_id,),
        ).fetchone()
        if not row or not row[0]:
            return None
        try:
            data = json.loads(row[0])
            return CompositeCitationMapView(
                citation_count=data.get("citation_count", 0),
                parent_citation_count=data.get("parent_citation_count", 0),
                child_citation_count=data.get("child_citation_count", 0),
                citations=data.get("citations", []),
            )
        except (json.JSONDecodeError, TypeError):
            return None

    def _get_source_runs(self, rv_id: str, conn) -> list[ReportSourceRunView]:
        rows = conn.execute(
            "SELECT rvs.research_run_id, rvs.attempt_id, "
            "COALESCE(rr.status, 'unknown'), "
            "COALESCE(rr.final_report_artifact_id, '') AS report_artifact_id "
            "FROM report_version_sources rvs "
            "LEFT JOIN research_runs rr ON rr.research_run_id = rvs.research_run_id "
            "WHERE rvs.report_version_id = ?",
            (rv_id,),
        ).fetchall()
        result: list[ReportSourceRunView] = []
        for r in rows:
            run_id = r[0]
            conn.execute(
                "SELECT COUNT(*) FROM research_attempts ra "
                "WHERE ra.research_run_id = ? AND ra.status = 'completed'",
                (run_id,),
            ).fetchone()  # validate attempt exists
            # Evidence count comes from attempt evidence.db; we approximate via attempt status
            ev_count = 0
            # Try to get from research_run_artifacts coverage_trace
            ct_row = conn.execute(
                "SELECT content_json FROM research_run_artifacts "
                "WHERE research_run_id = ? AND artifact_type = 'coverage_trace' "
                "ORDER BY created_at DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            if ct_row and ct_row[0]:
                try:
                    ct = json.loads(ct_row[0])
                    for item in ct.get("items", []):
                        ev_count += item.get("evidence_count", 0)
                except (json.JSONDecodeError, TypeError):
                    pass
            result.append(ReportSourceRunView(
                research_run_id=r[0],
                attempt_id=r[1],
                status=r[2],
                evidence_count=ev_count,
                report_artifact_id=r[3] if r[3] else None,
            ))
        return result

    def _get_audit_artifacts(
        self,
        workspace_id: str,
        rv_id: str,
        conn,
    ) -> dict[str, AuditArtifactView]:
        row = conn.execute(
            "SELECT ra.trace_dir, ra.artifact_dir "
            "FROM report_version_sources rvs "
            "JOIN research_attempts ra ON ra.attempt_id = rvs.attempt_id "
            "WHERE rvs.report_version_id = ? "
            "ORDER BY rvs.selection_order ASC, ra.attempt_number DESC LIMIT 1",
            (rv_id,),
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
                    f"/api/workspaces/{workspace_id}/ui/report-versions/{rv_id}"
                    f"/audit-artifacts/{key}"
                )
        return result

    def _get_coverage_summary(self, rv_id: str, conn) -> CompositeCoverageSummary:
        row = conn.execute(
            "SELECT content_json FROM report_version_artifacts "
            "WHERE report_version_id = ? AND artifact_type = 'composite_coverage' "
            "ORDER BY created_at DESC LIMIT 1",
            (rv_id,),
        ).fetchone()
        if row and row[0]:
            try:
                data = json.loads(row[0])
                cs = data.get("coverage_summary", {})
                return CompositeCoverageSummary(
                    total=cs.get("total", 0),
                    covered=cs.get("covered", 0),
                    weak=cs.get("weak", 0),
                    missing=cs.get("missing", 0),
                    pending=cs.get("pending", 0),
                    coverage_ratio=cs.get("coverage_ratio", 0.0),
                )
            except (json.JSONDecodeError, TypeError):
                pass
        return CompositeCoverageSummary(total=0, covered=0, weak=0, missing=0, pending=0, coverage_ratio=0.0)

    def _get_coverage_items(self, rv_id: str, conn) -> list[CoverageTraceItemView]:
        row = conn.execute(
            "SELECT content_json FROM report_version_artifacts "
            "WHERE report_version_id = ? AND artifact_type = 'composite_coverage' "
            "ORDER BY created_at DESC LIMIT 1",
            (rv_id,),
        ).fetchone()
        if not row or not row[0]:
            return []
        try:
            data = json.loads(row[0])
        except (json.JSONDecodeError, TypeError):
            return []
        result: list[CoverageTraceItemView] = []
        for item in data.get("items", []):
            if not isinstance(item, dict):
                continue
            coverage_id = str(
                item.get("coverage_item_id")
                or item.get("coverage_id")
                or item.get("item_key")
                or ""
            )
            item_key = str(item.get("item_key") or item.get("semantic_key") or coverage_id)
            result.append(
                CoverageTraceItemView(
                    coverage_item_id=coverage_id,
                    item_key=item_key,
                    title=str(item.get("title") or item_key or coverage_id),
                    status=str(item.get("status") or "unknown"),
                    evidence_count=int(item.get("evidence_count") or 0),
                )
            )
        return result

    def _get_evidence_summary(self, rv_id: str, conn) -> EvidenceSummary:
        row = conn.execute(
            "SELECT content_json FROM report_version_artifacts "
            "WHERE report_version_id = ? AND artifact_type = 'evidence_index' "
            "ORDER BY created_at DESC LIMIT 1",
            (rv_id,),
        ).fetchone()
        if row and row[0]:
            try:
                data = json.loads(row[0])
                entries = data.get("entries", [])
                ext = sum(1 for e in entries if e.get("is_external_source"))
                providers: dict[str, int] = {}
                for e in entries:
                    sp = e.get("search_provider", "unknown")
                    providers[sp] = providers.get(sp, 0) + 1
                return EvidenceSummary(total=len(entries), external=ext, providers=providers)
            except (json.JSONDecodeError, TypeError):
                pass
        return EvidenceSummary(total=0, external=0, providers={})

    def _get_followup_contexts(self, rv_id: str, conn) -> list[ReportFollowupContextSummary]:
        rows = conn.execute(
            "SELECT followup_context_id, conversation_id, scope_mode, status, created_at "
            "FROM report_followup_contexts WHERE report_version_id = ?",
            (rv_id,),
        ).fetchall()
        result: list[ReportFollowupContextSummary] = []
        for r in rows:
            qa_count_row = conn.execute(
                "SELECT COUNT(*) FROM qa_runs WHERE conversation_id = ?",
                (r[1],),
            ).fetchone()
            qa_count = qa_count_row[0] if qa_count_row else 0
            result.append(ReportFollowupContextSummary(
                followup_context_id=r[0],
                conversation_id=r[1],
                scope_mode=r[2],
                status=r[3],
                qa_run_count=qa_count,
                created_at=datetime.fromisoformat(r[4]) if r[4] else None,
            ))
        return result

    def _get_verifications(self, rv_id: str, conn) -> list[VerificationRunSummary]:
        rows = conn.execute(
            "SELECT vr.verification_run_id, vr.status, vr.verifier_mode, vr.created_at, "
            "COALESCE((SELECT COUNT(*) FROM verification_findings vf "
            "WHERE vf.verification_run_id = vr.verification_run_id), 0) AS finding_count "
            "FROM verification_runs vr WHERE vr.report_version_id = ? "
            "ORDER BY vr.created_at DESC",
            (rv_id,),
        ).fetchall()
        return [
            VerificationRunSummary(
                verification_run_id=r[0],
                status=r[1],
                verifier_mode=r[2],
                finding_count=r[4],
                created_at=datetime.fromisoformat(r[3]) if r[3] else None,
            )
            for r in rows
        ]

    def _get_baseline_snapshot(
        self, rv_id: str, conn
    ) -> ReportBaselineSnapshotView | None:
        if not _table_exists(conn, "report_baseline_snapshots"):
            return None
        row = conn.execute(
            """SELECT * FROM report_baseline_snapshots
               WHERE report_version_id = ?""",
            (rv_id,),
        ).fetchone()
        if row is None:
            return None
        return ReportBaselineSnapshotView(
            baseline_snapshot_id=str(row["baseline_snapshot_id"]),
            status=str(row["baseline_status"]),
            source_set_checksum=str(row["source_set_checksum"]),
            source_summary=self._json_load(row["source_summary_json"], {}),
            evidence_summary=self._json_load(row["evidence_summary_json"], {}),
            claim_summary=self._json_load(row["claim_summary_json"], {}),
            citation_summary=self._json_load(row["citation_summary_json"], {}),
            coverage_summary=self._json_load(row["coverage_summary_json"], {}),
            verifier_summary=self._json_load(row["verifier_summary_json"], {}),
            artifact_contract=self._json_load(row["artifact_contract_json"], {}),
            warnings=self._json_load(row["warnings_json"], []),
            updated_at=(
                datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None
            ),
        )

    def _get_artifact_contract(
        self,
        workspace_id: str,
        rv_id: str,
        root_run_id: str,
        conn,
    ) -> ArtifactContractView | None:
        if not _table_exists(conn, "research_artifact_contracts"):
            return None
        row = conn.execute(
            """SELECT * FROM research_artifact_contracts
               WHERE workspace_id = ?
                 AND (report_version_id = ? OR research_run_id = ?)
               ORDER BY CASE WHEN report_version_id = ? THEN 0 ELSE 1 END,
                        updated_at DESC
               LIMIT 1""",
            (workspace_id, rv_id, root_run_id, rv_id),
        ).fetchone()
        if row is None:
            return None
        return ArtifactContractView(
            artifact_contract_id=str(row["artifact_contract_id"]),
            status=str(row["status"]),
            depth=str(row["depth"]),
            rag_profile=str(row["rag_profile"]),
            red_blue_mode=str(row["red_blue_mode"]),
            required_artifacts=self._json_load(row["required_artifacts_json"], []),
            optional_artifacts=self._json_load(row["optional_artifacts_json"], []),
            artifact_results=self._json_load(row["artifact_results_json"], {}),
            warnings=self._json_load(row["warnings_json"], []),
            failures=self._json_load(row["failures_json"], []),
            updated_at=(
                datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None
            ),
        )

    def _get_claim_graph_items(
        self,
        report_version_id: str,
        conn,
    ) -> list[ReportClaimGraphItemView]:
        if not _table_exists(conn, "report_claim_graph_items"):
            return []
        rows = conn.execute(
            """SELECT * FROM report_claim_graph_items
               WHERE report_version_id = ?
               ORDER BY claim_id ASC""",
            (report_version_id,),
        ).fetchall()
        return [
            ReportClaimGraphItemView(
                graph_item_id=str(row["graph_item_id"]),
                claim_id=str(row["claim_id"]),
                claim_text=str(row["claim_text"]),
                support_status=str(row["support_status"]),
                verifier_status=str(row["verifier_status"]),
                resolution_status=str(row["resolution_status"]),
                resolution_source=str(row["resolution_source"]),
                coverage_ids=self._json_load(row["coverage_ids_json"], []),
                citation_keys=self._json_load(row["citation_keys_json"], []),
                supporting_chunk_ids=self._json_load(
                    row["supporting_chunk_ids_json"], []
                ),
                contradicting_chunk_ids=self._json_load(
                    row["contradicting_chunk_ids_json"], []
                ),
                insufficient_chunk_ids=self._json_load(
                    row["insufficient_chunk_ids_json"], []
                ),
                source_refs=self._json_load(row["source_refs_json"], []),
                risk_level=row["risk_level"],
                confidence=row["confidence"],
                metadata=self._json_load(row["metadata_json"], {}),
            )
            for row in rows
        ]

    def _get_citation_graph_items(
        self,
        report_version_id: str,
        conn,
    ) -> list[ReportCitationGraphItemView]:
        if not _table_exists(conn, "report_citation_graph_items"):
            return []
        rows = conn.execute(
            """SELECT * FROM report_citation_graph_items
               WHERE report_version_id = ?
               ORDER BY citation_key ASC""",
            (report_version_id,),
        ).fetchall()
        return [
            ReportCitationGraphItemView(
                citation_graph_item_id=str(row["citation_graph_item_id"]),
                citation_key=str(row["citation_key"]),
                marker=row["marker"],
                claim_ids=self._json_load(row["claim_ids_json"], []),
                chunk_ids=self._json_load(row["chunk_ids_json"], []),
                document_ids=self._json_load(row["document_ids_json"], []),
                run_source_ids=self._json_load(row["run_source_ids_json"], []),
                source_refs=self._json_load(row["source_refs_json"], []),
                citation_safe=bool(row["citation_safe"]),
                verified=bool(row["verified"]),
                resolution_status=str(row["resolution_status"]),
                resolution_source=str(row["resolution_source"]),
                metadata=self._json_load(row["metadata_json"], {}),
            )
            for row in rows
        ]

    @staticmethod
    def _json_load(value: str | None, default):
        if not value:
            return default
        try:
            parsed = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return default
        return parsed if isinstance(parsed, type(default)) else default
