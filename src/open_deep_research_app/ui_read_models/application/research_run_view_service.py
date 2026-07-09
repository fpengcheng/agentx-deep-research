"""Research Run view service — aggregate run detail for frontend."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.domain.errors import (
    cross_workspace_rejected,
    run_not_found,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ArtifactContractView,
    ArtifactSummary,
    AuditArtifactView,
    ChildRunSummary,
    CitationEvidenceMapItemView,
    ClaimEvidenceMapItemView,
    CoverageTraceItemView,
    DiscoverySourceItemView,
    DiscoverySourceSummary,
    EvidenceGraphEdgeView,
    EvidenceGraphView,
    EvidenceMapSourceRefView,
    EvidenceSummary,
    PaginationView,
    RepairMergeSummaryView,
    ReportVersionSummary,
    ResearchAttemptSummary,
    ResearchRunArtifactsView,
    ResearchRunAuditView,
    ResearchRunCitationEvidenceView,
    ResearchRunClaimEvidenceView,
    ResearchRunCoverageView,
    ResearchRunDetailView,
    ResearchRunDiscoveryView,
    ResearchRunEventsView,
    ResearchRunEventView,
    ResearchRunEvidenceMapSummaryView,
    ResearchRunEvidenceMapView,
    ResearchRunListItemView,
    ResearchRunListView,
    ResearchRunOverviewCounts,
    ResearchRunOverviewView,
    ResearchRunReportOverview,
    ResearchRunSourceLifecycleView,
    ResearchRunSourcesView,
    ResearchRunSummary,
    ResearchRunTaskView,
    ResearchRunTotalsView,
    RunSourceItemView,
    RunSourceSummary,
    SourceLifecycleTimelineItemView,
    SourceRoutingItemView,
    SourceScopeEnforcementView,
    TaskTraceItemView,
    VerificationSummaryView,
)

logger = logging.getLogger(__name__)

AUDIT_ARTIFACT_FILES = {
    "canonical_effective_config": "canonical_effective_config.json",
    "resolved_model_matrix": "resolved_model_matrix.json",
    "run_manifest": "run_manifest.json",
    "artifact_manifest": "artifact_manifest.json",
    "budget_trace": "budget_trace.json",
    "coverage_trace": "coverage_trace.json",
    "coverage_evidence_pack": "coverage_evidence_pack.json",
    "retrieval_trace": "retrieval_trace.json",
    "retrieval_broker_trace": "retrieval_broker_trace.json",
    "source_routing_trace": "source_routing_trace.json",
    "provider_health_trace": "provider_health_trace.json",
    "provider_error_trace": "provider_error_trace.json",
    "fallback_trace": "fallback_trace.json",
    "dag_issues": "dag_issues.json",
    "failure_diagnostic": "failure_diagnostic.json",
    "gap_retrieval_trace": "gap_retrieval_trace.json",
    "gap_repair_summary": "gap_repair_summary.json",
    "synthesis_trace": "synthesis_trace.json",
    "synthesis_findings": "synthesis_findings.json",
    "writer_argument_input": "writer_argument_input.json",
    "writer_trace": "writer_trace.json",
    "claim_evidence_outline": "claim_evidence_outline.json",
    "claim_support_sets": "claim_support_sets.json",
    "claim_evidence_bindings": "claim_evidence_bindings.json",
    "citation_render_trace": "citation_render_trace.json",
    "red_blue_audit": "red_blue_audit.json",
    "active_search_trace": "active_search_trace.json",
    "iterative_retrieval_trace": "iterative_retrieval_trace.json",
}


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn, table_name: str) -> set[str]:
    if not _table_exists(conn, table_name):
        return set()
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table_name})")}


class ResearchRunViewService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def _ensure_workspace(self, workspace_id: str, run_id: str, conn) -> None:
        row = conn.execute(
            "SELECT workspace_id, status FROM research_runs WHERE research_run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise run_not_found()
        if row[0] != workspace_id:
            raise cross_workspace_rejected()

    def build_list_view(self, workspace_id: str) -> ResearchRunListView:
        with get_connection(self._db_path) as conn:
            ws_row = conn.execute(
                "SELECT status FROM workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
            if ws_row is None:
                from open_deep_research_app.core.errors import AppError
                raise AppError(code="UI_WORKSPACE_NOT_FOUND", message="Workspace not found.", status_code=404)

            session_join = (
                "rs.research_session_id, rs.question, "
                if _table_exists(conn, "research_sessions")
                else "NULL AS research_session_id, NULL AS question, "
            )
            session_join_clause = (
                "LEFT JOIN research_sessions rs ON rs.research_run_id = rr.research_run_id "
                if _table_exists(conn, "research_sessions")
                else ""
            )
            rows = conn.execute(
                "SELECT rr.research_run_id, rr.workspace_id, rr.snapshot_id, rr.status, "
                "COALESCE((SELECT content_json FROM research_run_artifacts "
                "  WHERE research_run_id = rr.research_run_id AND artifact_type = 'coverage_trace' "
                "  LIMIT 1), '{}') AS coverage_json, "
                "COALESCE((SELECT content_json FROM research_run_artifacts "
                "  WHERE research_run_id = rr.research_run_id AND artifact_type = 'dag_plan' "
                "  LIMIT 1), '{}') AS dag_json, "
                f"{session_join}rr.created_at, rr.updated_at "
                "FROM research_runs rr "
                f"{session_join_clause}"
                "WHERE rr.workspace_id = ? "
                "ORDER BY rr.created_at DESC LIMIT 100",
                (workspace_id,),
            ).fetchall()

            runs: list[ResearchRunListItemView] = []
            for r in rows:
                cov_count = 0
                task_count = 0
                try:
                    ct = json.loads(str(r[4])) if r[4] else {}
                    cov_count = len(ct.get("items", []))
                except (json.JSONDecodeError, TypeError):
                    cov_count = 0
                try:
                    dp = json.loads(str(r[5])) if r[5] else {}
                    task_count = len(dp.get("tasks", []))
                except (json.JSONDecodeError, TypeError):
                    task_count = 0

                art_count_row = conn.execute(
                    "SELECT COUNT(*) FROM research_run_artifacts WHERE research_run_id = ?",
                    (r[0],),
                ).fetchone()
                art_count = art_count_row[0] if art_count_row else 0

                runs.append(ResearchRunListItemView(
                    research_run_id=str(r[0]),
                    workspace_id=str(r[1]) if r[1] else None,
                    snapshot_id=str(r[2]) if r[2] else None,
                    research_session_id=str(r[6]) if r[6] else None,
                    research_session_question=str(r[7]) if r[7] else None,
                    status=str(r[3]),
                    title=None,
                    coverage_item_count=cov_count,
                    task_count=task_count,
                    evidence_count=0,
                    artifact_count=art_count,
                    created_at=datetime.fromisoformat(r[8]) if r[8] else datetime.now(),
                    updated_at=datetime.fromisoformat(r[9]) if r[9] else None,
                ))

            totals = self._compute_totals(workspace_id, conn)
            snap = self._get_snapshot_summary(workspace_id, conn)

        return ResearchRunListView(
            workspace_id=workspace_id,
            snapshot_summary=snap,
            runs=runs,
            totals=totals,
        )

    def list_runs(self, workspace_id: str) -> ResearchRunListView:
        return self.build_list_view(workspace_id)

    def build_overview(self, workspace_id: str, run_id: str) -> ResearchRunOverviewView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            run = self._get_run_summary(run_id, conn)
            attempts = self._get_attempts(run_id, conn)
            reports = self._get_report_versions(run_id, conn)
            artifact_contract = self._get_artifact_contract(workspace_id, run_id, conn)
            audit_count = len(self._audit_artifact_index(run_id, conn))
            verification_summary = self._get_verification_summary(
                run_id,
                conn,
                {},
            )
            coverage_count = len(self._get_coverage_items(run_id, conn))
            task_count = len(self._get_task_items(run_id, conn))
            documents, chunks = self._latest_attempt_evidence_counts(run_id, conn)
            claim_count = self._claim_count_from_traces(run_id, conn)
            citation_count = self._citation_count_from_traces(run_id, conn)
            artifact_count = self._count_rows(
                conn,
                "research_run_artifacts",
                "research_run_id = ?",
                (run_id,),
            )
            event_count = self._count_rows(
                conn,
                "research_run_events",
                "research_run_id = ?",
                (run_id,),
            )
            source_count = max(documents, self._cheap_run_source_count(run_id, conn))

        latest_report = reports[0] if reports else None
        return ResearchRunOverviewView(
            run=run,
            attempts=attempts,
            counts=ResearchRunOverviewCounts(
                coverage_items=coverage_count,
                task_items=task_count,
                documents=documents,
                sources=source_count,
                chunks=chunks,
                claims=claim_count,
                citations=citation_count,
                graph_edges=documents + chunks + claim_count + citation_count,
                artifacts=artifact_count,
                events=event_count,
                audit_panels=audit_count,
            ),
            report=ResearchRunReportOverview(
                latest_report_version_id=(
                    latest_report.report_version_id if latest_report else None
                ),
                latest_report_status=latest_report.status if latest_report else None,
                final_report_artifact_id=self._latest_final_report_artifact_id(run_id),
                report_versions=reports,
            ),
            artifact_contract=artifact_contract,
            verification_summary=verification_summary,
        )

    def build_coverage_view(
        self,
        workspace_id: str,
        run_id: str,
    ) -> ResearchRunCoverageView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            return ResearchRunCoverageView(
                coverage_items=self._get_coverage_items(run_id, conn),
            )

    def build_task_view(
        self,
        workspace_id: str,
        run_id: str,
    ) -> ResearchRunTaskView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            return ResearchRunTaskView(task_items=self._get_task_items(run_id, conn))

    def build_sources_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> ResearchRunSourcesView:
        limit, offset = self._normalize_page(limit, offset)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            sources = self._get_run_sources(run_id, conn)
            self._apply_verified_source_status(run_id, sources, conn)
            self._apply_promotion_status(workspace_id, sources, conn)
            total = len(sources)
            return ResearchRunSourcesView(
                source_summary=self._summarize_sources(sources),
                source_items=[
                    self._slim_run_source(source)
                    for source in sources[offset:offset + limit]
                ],
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_discovery_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> ResearchRunDiscoveryView:
        limit, offset = self._normalize_page(limit, offset)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            sources = self._get_run_sources(run_id, conn)
            discovery = self._get_discovery_sources(run_id, conn, sources)
            source_routes = self._get_source_route_items(run_id, conn)
            source_scope_enforcement = self._get_source_scope_enforcement(
                run_id,
                conn,
                source_routes,
                discovery,
            )
            total = len(discovery)
            return ResearchRunDiscoveryView(
                discovery_summary=self._summarize_discovery(discovery),
                discovery_items=[
                    self._slim_discovery_source(item)
                    for item in discovery[offset:offset + limit]
                ],
                source_scope_enforcement=source_scope_enforcement,
                source_route_items=[
                    route.model_copy(update={"metadata": {}})
                    for route in source_routes
                ],
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_source_lifecycle_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> ResearchRunSourceLifecycleView:
        limit, offset = self._normalize_page(limit, offset, default=100)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            items = self._get_source_lifecycle_timeline(workspace_id, run_id, conn)
            total = len(items)
            return ResearchRunSourceLifecycleView(
                source_lifecycle_timeline=items[offset:offset + limit],
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_evidence_map_summary(
        self,
        workspace_id: str,
        run_id: str,
    ) -> ResearchRunEvidenceMapSummaryView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            documents, chunks = self._latest_attempt_evidence_counts(run_id, conn)
            return ResearchRunEvidenceMapSummaryView(
                source_count=max(documents, self._cheap_run_source_count(run_id, conn)),
                document_count=documents,
                chunk_count=chunks,
                claim_count=self._claim_count_from_traces(run_id, conn),
                citation_count=self._citation_count_from_traces(run_id, conn),
                edge_count_estimate=documents + chunks,
                top_cited_sources=[],
            )

    def build_evidence_map_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        include_graph: bool = True,
    ) -> ResearchRunEvidenceMapView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            sources = self._get_run_sources(run_id, conn)
            coverage = self._get_coverage_items(run_id, conn)
            tasks = self._get_task_items(run_id, conn)
            claim_items = self._get_claim_evidence_items(run_id, conn, sources)
            citation_items = self._get_citation_evidence_items(run_id, conn, sources)
            graph = (
                self._get_evidence_graph(
                    run_id=run_id,
                    conn=conn,
                    sources=sources,
                    coverage_items=coverage,
                    task_items=tasks,
                    claim_items=claim_items,
                    citation_items=citation_items,
                )
                if include_graph
                else EvidenceGraphView()
            )
            return ResearchRunEvidenceMapView(
                evidence_graph=graph,
                source_items=[self._slim_run_source(source) for source in sources],
                claim_evidence_items=[
                    item.model_copy(update={"metadata": {}})
                    for item in claim_items
                ],
                citation_evidence_items=[
                    item.model_copy(update={"metadata": {}})
                    for item in citation_items
                ],
            )

    def build_claim_evidence_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> ResearchRunClaimEvidenceView:
        limit, offset = self._normalize_page(limit, offset)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            sources = self._get_run_sources(run_id, conn)
            items = self._get_claim_evidence_items(run_id, conn, sources)
            total = len(items)
            page = [
                item.model_copy(update={"metadata": {}})
                for item in items[offset:offset + limit]
            ]
            return ResearchRunClaimEvidenceView(
                claim_evidence_items=page,
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_citation_evidence_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> ResearchRunCitationEvidenceView:
        limit, offset = self._normalize_page(limit, offset)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            payload = self._read_trace_payload(
                run_id,
                conn,
                "citation_render_trace.json",
            )
            references = (
                payload.get("references")
                if isinstance(payload, dict)
                else []
            )
            if not isinstance(references, list):
                references = []
            total = len(references)
            page_refs = references[offset:offset + limit]
            items: list[CitationEvidenceMapItemView] = []
            for index, reference in enumerate(page_refs, start=offset + 1):
                if not isinstance(reference, dict):
                    continue
                chunk_ids = [
                    str(item)
                    for item in (
                        reference.get("chunk_ids")
                        or reference.get("cited_chunk_ids")
                        or (
                            [reference.get("chunk_id")]
                            if reference.get("chunk_id")
                            else []
                        )
                    )
                    if str(item)
                ]
                document_ids = [
                    str(item)
                    for item in (
                        reference.get("document_ids")
                        or reference.get("cited_document_ids")
                        or (
                            [reference.get("document_id")]
                            if reference.get("document_id")
                            else []
                        )
                    )
                    if str(item)
                ]
                items.append(
                    CitationEvidenceMapItemView(
                        citation_key=str(
                            reference.get("citation_key")
                            or reference.get("marker")
                            or reference.get("number")
                            or f"citation:{index}"
                        ),
                        marker=(
                            str(reference.get("marker"))
                            if reference.get("marker") is not None
                            else None
                        ),
                        chunk_ids=chunk_ids,
                        document_ids=document_ids,
                        source_count=0,
                        sources=[],
                        metadata={},
                    )
                )
            page = [
                item.model_copy(update={"metadata": {}})
                for item in items
            ]
            return ResearchRunCitationEvidenceView(
                citation_evidence_items=page,
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_audit_view(
        self,
        workspace_id: str,
        run_id: str,
    ) -> ResearchRunAuditView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            audit = self._get_audit_artifacts(workspace_id, run_id, conn)
            artifact_contract = self._get_artifact_contract(workspace_id, run_id, conn)
            return ResearchRunAuditView(
                audit=audit,
                artifact_contract=artifact_contract,
                contract_warnings=(
                    artifact_contract.warnings if artifact_contract is not None else []
                ),
            )

    def build_events_view(
        self,
        workspace_id: str,
        run_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> ResearchRunEventsView:
        limit, offset = self._normalize_page(limit, offset, default=100)
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            events = self._get_events(run_id, conn)
            total = len(events)
            return ResearchRunEventsView(
                events=events[offset:offset + limit],
                pagination=self._pagination(total=total, limit=limit, offset=offset),
            )

    def build_artifacts_view(
        self,
        workspace_id: str,
        run_id: str,
    ) -> ResearchRunArtifactsView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)
            return ResearchRunArtifactsView(artifacts=self._get_artifacts(run_id, conn))

    def build_detail(self, workspace_id: str, run_id: str) -> ResearchRunDetailView:
        with get_connection(self._db_path) as conn:
            self._ensure_workspace(workspace_id, run_id, conn)

            run = self._get_run_summary(run_id, conn)
            attempts = self._get_attempts(run_id, conn)
            coverage = self._get_coverage_items(run_id, conn)
            tasks = self._get_task_items(run_id, conn)
            evidence = self._get_evidence_summary(run_id, conn)
            documents, _chunks = self._latest_attempt_evidence_counts(run_id, conn)
            source_summary = RunSourceSummary(
                total=max(documents, self._cheap_run_source_count(run_id, conn)),
            )
            discovery_summary = DiscoverySourceSummary()
            source_routes: list[SourceRoutingItemView] = []
            source_scope_enforcement = None
            source_lifecycle_timeline: list[SourceLifecycleTimelineItemView] = []
            claim_evidence: list[ClaimEvidenceMapItemView] = []
            citation_evidence: list[CitationEvidenceMapItemView] = []
            evidence_graph = EvidenceGraphView()
            events = self._get_events(run_id, conn)
            artifacts = self._get_artifacts(run_id, conn)
            audit = self._get_audit_artifacts(workspace_id, run_id, conn)
            verification_summary = self._get_verification_summary(run_id, conn, audit)
            artifact_contract = self._get_artifact_contract(
                workspace_id, run_id, conn
            )
            children = self._get_children(run_id, conn)
            repair_merge_summaries = self._get_repair_merge_summaries(
                workspace_id,
                run_id,
                conn,
            )
            reports = self._get_report_versions(run_id, conn)

        return ResearchRunDetailView(
            run=run,
            attempts=attempts,
            coverage_items=coverage,
            task_items=tasks,
            evidence_summary=evidence,
            verification_summary=verification_summary,
            source_summary=source_summary,
            source_items=[],
            discovery_summary=discovery_summary,
            discovery_items=[],
            source_scope_enforcement=source_scope_enforcement,
            source_route_items=source_routes,
            source_lifecycle_timeline=source_lifecycle_timeline,
            claim_evidence_items=claim_evidence,
            citation_evidence_items=citation_evidence,
            evidence_graph=evidence_graph,
            events=events,
            artifacts=artifacts,
            audit=audit,
            artifact_contract=artifact_contract,
            contract_warnings=(
                artifact_contract.warnings if artifact_contract is not None else []
            ),
            child_runs=children,
            repair_merge_summaries=repair_merge_summaries,
            report_versions=reports,
        )

    def _get_run_summary(self, run_id: str, conn) -> ResearchRunSummary:
        if _table_exists(conn, "research_sessions"):
            session_select = "rs.research_session_id, rs.question, "
            session_join = (
                "LEFT JOIN research_sessions rs ON rs.research_run_id = rr.research_run_id "
            )
        else:
            session_select = "NULL AS research_session_id, NULL AS question, "
            session_join = ""
        row = conn.execute(
            "SELECT rr.research_run_id, rr.status, rr.outcome, rr.current_attempt_number, "
            f"rr.snapshot_id, {session_select}rr.created_at "
            "FROM research_runs rr "
            f"{session_join}"
            "WHERE rr.research_run_id = ?",
            (run_id,),
        ).fetchone()
        return ResearchRunSummary(
            research_run_id=row[0],
            status=row[1],
            outcome=row[2],
            current_attempt_number=row[3],
            snapshot_id=row[4],
            research_session_id=row[5],
            research_session_question=row[6],
            created_at=datetime.fromisoformat(row[7]),
        )

    def _get_attempts(self, run_id: str, conn) -> list[ResearchAttemptSummary]:
        rows = conn.execute(
            "SELECT attempt_id, attempt_number, status, started_at, finished_at, "
            "evidence_store_path FROM research_attempts WHERE research_run_id = ? "
            "ORDER BY attempt_number",
            (run_id,),
        ).fetchall()
        return [
            ResearchAttemptSummary(
                attempt_id=r[0],
                attempt_number=r[1],
                status=r[2],
                started_at=r[3],
                finished_at=r[4],
                evidence_store_path=r[5],
            )
            for r in rows
        ]

    def _get_coverage_items(self, run_id: str, conn) -> list[CoverageTraceItemView]:
        coverage_pack_index = self._coverage_pack_summary_index(run_id, conn)
        rows = conn.execute(
            "SELECT content_json FROM research_run_artifacts "
            "WHERE research_run_id = ? AND artifact_type = 'coverage_trace' "
            "ORDER BY created_at DESC LIMIT 1",
            (run_id,),
        ).fetchall()
        items: list[CoverageTraceItemView] = []
        for r in rows:
            try:
                data = json.loads(r[0] or "{}")
                for item in data.get("items", []):
                    coverage_id = str(
                        item.get("coverage_item_id")
                        or item.get("coverage_id")
                        or item.get("item_key")
                        or ""
                    )
                    pack_summary = coverage_pack_index.get(coverage_id, {})
                    items.append(
                        CoverageTraceItemView(
                            coverage_item_id=coverage_id,
                            item_key=str(
                                item.get("item_key") or coverage_id
                            ),
                            title=str(
                                item.get("title")
                                or item.get("description")
                                or pack_summary.get("description")
                                or coverage_id
                            ),
                            status=str(
                                item.get("status")
                                or pack_summary.get("status")
                                or "pending"
                            ),
                            evidence_count=int(
                                pack_summary.get("evidence_count")
                                or item.get("evidence_count")
                                or 0
                            ),
                        )
                    )
            except (json.JSONDecodeError, TypeError):
                pass
        if not items and coverage_pack_index:
            return [
                CoverageTraceItemView(
                    coverage_item_id=coverage_id,
                    item_key=coverage_id,
                    title=str(summary.get("description") or coverage_id),
                    status=str(summary.get("status") or "unknown"),
                    evidence_count=int(summary.get("evidence_count") or 0),
                )
                for coverage_id, summary in coverage_pack_index.items()
            ]
        return items

    def _coverage_pack_summary_index(self, run_id: str, conn) -> dict[str, dict[str, Any]]:
        payload = self._read_trace_payload(run_id, conn, "coverage_evidence_pack.json")
        if not isinstance(payload, list):
            return {}
        summary: dict[str, dict[str, Any]] = {}
        for pack in payload:
            if not isinstance(pack, dict):
                continue
            coverage_id = str(pack.get("coverage_id") or "").strip()
            if not coverage_id:
                continue
            evidence_coverage = pack.get("evidence_coverage")
            evidence_coverage = evidence_coverage if isinstance(evidence_coverage, dict) else {}
            top_evidence = pack.get("top_evidence")
            top_evidence = top_evidence if isinstance(top_evidence, list) else []
            summary[coverage_id] = {
                "description": pack.get("coverage_description"),
                "status": pack.get("coverage_status"),
                "evidence_count": int(
                    evidence_coverage.get("evidence_count") or len(top_evidence)
                ),
            }
        return summary

    def _get_evidence_graph(
        self,
        *,
        run_id: str,
        conn,
        sources: list[RunSourceItemView],
        coverage_items: list[CoverageTraceItemView],
        task_items: list[TaskTraceItemView],
        claim_items: list[ClaimEvidenceMapItemView],
        citation_items: list[CitationEvidenceMapItemView],
        edge_limit: int = 1200,
    ) -> EvidenceGraphView:
        edges: list[EvidenceGraphEdgeView] = []
        edge_keys: set[str] = set()
        nodes: set[tuple[str, str]] = set()
        node_type_counts: dict[str, int] = {}
        relation_counts: dict[str, int] = {}
        warnings: list[str] = []

        def add_node(node_type: str, node_id: str) -> None:
            node_id = str(node_id or "").strip()
            if not node_id:
                return
            key = (node_type, node_id)
            if key in nodes:
                return
            nodes.add(key)
            node_type_counts[node_type] = node_type_counts.get(node_type, 0) + 1

        def add_edge(
            relation: str,
            from_type: str,
            from_id: str | None,
            to_type: str,
            to_id: str | None,
            metadata: dict[str, Any] | None = None,
        ) -> None:
            source_id = str(from_id or "").strip()
            target_id = str(to_id or "").strip()
            if not source_id or not target_id:
                return
            edge_key = "|".join([relation, from_type, source_id, to_type, target_id])
            if edge_key in edge_keys:
                return
            edge_keys.add(edge_key)
            add_node(from_type, source_id)
            add_node(to_type, target_id)
            relation_counts[relation] = relation_counts.get(relation, 0) + 1
            if len(edges) >= edge_limit:
                return
            edges.append(
                EvidenceGraphEdgeView(
                    edge_id="edge:" + self._stable_hash(edge_key),
                    relation=relation,
                    from_type=from_type,
                    from_id=source_id,
                    to_type=to_type,
                    to_id=target_id,
                    metadata=metadata or {},
                )
            )

        for coverage in coverage_items:
            add_node("coverage", coverage.coverage_item_id or coverage.item_key)
        for task in task_items:
            add_node("task", task.task_id)
            for coverage_id in task.coverage_ids:
                add_edge("task_covers", "task", task.task_id, "coverage", coverage_id)
        for source in sources:
            add_node("source", source.run_source_id)
            if source.document_id:
                add_edge(
                    "source_document",
                    "source",
                    source.run_source_id,
                    "document",
                    source.document_id,
                    {"title": source.title, "domain": source.domain},
                )
            for task_id in source.task_ids:
                add_edge("task_used_source", "task", task_id, "source", source.run_source_id)
            for coverage_id in source.coverage_ids:
                add_edge(
                    "coverage_used_source",
                    "coverage",
                    coverage_id,
                    "source",
                    source.run_source_id,
                )
            for chunk_id in source.verified_chunk_ids:
                add_edge(
                    "source_chunk",
                    "source",
                    source.run_source_id,
                    "chunk",
                    chunk_id,
                )
        self._add_document_chunk_graph_edges(
            run_id=run_id,
            conn=conn,
            add_edge=add_edge,
        )
        for claim in claim_items:
            add_node("claim", claim.claim_id)
            for coverage_id in claim.coverage_ids:
                add_edge("coverage_claim", "coverage", coverage_id, "claim", claim.claim_id)
            for chunk_id in claim.primary_chunk_ids:
                add_edge(
                    "claim_primary_evidence",
                    "claim",
                    claim.claim_id,
                    "chunk",
                    chunk_id,
                    {"support_set_id": claim.support_set_id},
                )
            for chunk_id in claim.supporting_chunk_ids:
                add_edge(
                    "claim_supporting_evidence",
                    "claim",
                    claim.claim_id,
                    "chunk",
                    chunk_id,
                    {"support_set_id": claim.support_set_id},
                )
            for chunk_id in claim.context_chunk_ids:
                add_edge(
                    "claim_context_evidence",
                    "claim",
                    claim.claim_id,
                    "chunk",
                    chunk_id,
                    {"support_set_id": claim.support_set_id},
                )
            for chunk_id in claim.structured_chunk_ids:
                add_edge(
                    "claim_structured_evidence",
                    "claim",
                    claim.claim_id,
                    "chunk",
                    chunk_id,
                    {"support_set_id": claim.support_set_id},
                )
            for chunk_id in claim.contradicting_chunk_ids:
                add_edge(
                    "claim_contradicting_evidence",
                    "claim",
                    claim.claim_id,
                    "chunk",
                    chunk_id,
                    {"support_set_id": claim.support_set_id},
                )
            for chunk_id in claim.chunk_ids:
                add_edge("claim_supported_by_chunk", "claim", claim.claim_id, "chunk", chunk_id)
            for source in claim.sources:
                if source.run_source_id:
                    add_edge(
                        "claim_supported_by_source",
                        "claim",
                        claim.claim_id,
                        "source",
                        source.run_source_id,
                        {
                            "support_label": source.support_label,
                            "support_score": source.support_score,
                        },
                    )
                for chunk_id in source.chunk_ids:
                    add_edge(
                        "claim_supported_by_chunk",
                        "claim",
                        claim.claim_id,
                        "chunk",
                        chunk_id,
                    )
        for citation in citation_items:
            add_node("citation", citation.citation_key)
            for claim_id in citation.claim_ids:
                add_edge(
                    "citation_belongs_to_claim",
                    "citation",
                    citation.citation_key,
                    "claim",
                    claim_id,
                    {"support_set_ids": citation.support_set_ids},
                )
            for chunk_id in citation.chunk_ids:
                add_edge(
                    "citation_anchors_primary_chunk",
                    "citation",
                    citation.citation_key,
                    "chunk",
                    chunk_id,
                )
                add_edge(
                    "citation_resolves_to_chunk",
                    "citation",
                    citation.citation_key,
                    "chunk",
                    chunk_id,
                )
            for chunk_id in citation.supporting_chunk_ids:
                add_edge(
                    "citation_related_supporting_chunk",
                    "citation",
                    citation.citation_key,
                    "chunk",
                    chunk_id,
                )
            for chunk_id in citation.context_chunk_ids:
                add_edge(
                    "citation_related_context_chunk",
                    "citation",
                    citation.citation_key,
                    "chunk",
                    chunk_id,
                )
            for document_id in citation.document_ids:
                add_edge(
                    "citation_resolves_to_document",
                    "citation",
                    citation.citation_key,
                    "document",
                    document_id,
                )
            for source in citation.sources:
                if source.run_source_id:
                    add_edge(
                        "citation_resolves_to_source",
                        "citation",
                        citation.citation_key,
                        "source",
                        source.run_source_id,
                    )

        if len(edge_keys) > edge_limit:
            warnings.append(f"edge_list_truncated_to_{edge_limit}")
        return EvidenceGraphView(
            node_count=len(nodes),
            edge_count=len(edge_keys),
            relation_counts=relation_counts,
            node_type_counts=node_type_counts,
            edges=edges,
            warnings=warnings,
        )

    def _add_document_chunk_graph_edges(
        self,
        *,
        run_id: str,
        conn,
        add_edge,
    ) -> None:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not _table_exists(evidence_conn, "evidence_chunks"):
                    return
                rows = evidence_conn.execute(
                    """
                    SELECT document_id, chunk_id
                    FROM evidence_chunks
                    ORDER BY document_id, chunk_id
                    """
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_evidence_graph_chunks", extra={"run_id": run_id})
            return
        for row in rows:
            add_edge(
                "document_chunk",
                "document",
                str(row["document_id"] or ""),
                "chunk",
                str(row["chunk_id"] or ""),
            )

    def _get_task_items(self, run_id: str, conn) -> list[TaskTraceItemView]:
        rows = conn.execute(
            "SELECT content_json FROM research_run_artifacts "
            "WHERE research_run_id = ? AND artifact_type = 'dag_plan' "
            "ORDER BY created_at DESC LIMIT 1",
            (run_id,),
        ).fetchall()
        items: list[TaskTraceItemView] = []
        for r in rows:
            try:
                data = json.loads(r[0] or "{}")
                for task in data.get("tasks", []):
                    items.append(TaskTraceItemView(
                        task_id=task.get("task_id", ""),
                        status=task.get("status", "unknown"),
                        coverage_ids=task.get("coverage_ids", []),
                    ))
            except (json.JSONDecodeError, TypeError):
                pass
        return items

    def _get_evidence_summary(self, run_id: str, conn) -> EvidenceSummary:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return EvidenceSummary(total=0, external=0, providers={})
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not _table_exists(evidence_conn, "evidence"):
                    return EvidenceSummary(total=0, external=0, providers={})
                row = evidence_conn.execute(
                    "SELECT COUNT(*) AS total, "
                    "SUM(CASE WHEN COALESCE(is_external_source, 1) THEN 1 ELSE 0 END) AS external "
                    "FROM evidence"
                ).fetchone()
                provider_rows = evidence_conn.execute(
                    "SELECT COALESCE(search_provider, 'unknown') AS provider, COUNT(*) AS count "
                    "FROM evidence GROUP BY COALESCE(search_provider, 'unknown')"
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_run_evidence_summary", extra={"run_id": run_id})
            return EvidenceSummary(total=0, external=0, providers={})
        return EvidenceSummary(
            total=int(row["total"] or 0) if row else 0,
            external=int(row["external"] or 0) if row else 0,
            providers={str(r["provider"]): int(r["count"] or 0) for r in provider_rows},
        )

    def _get_verification_summary(
        self,
        run_id: str,
        conn,
        audit: dict[str, AuditArtifactView],
    ) -> VerificationSummaryView:
        red_blue = audit.get("red_blue_audit")
        audit_summary = red_blue.summary if red_blue is not None else {}
        binding_method_counts = self._dict_int_counts(
            audit_summary.get("binding_method_counts")
        )
        has_audit_binding_method_counts = bool(binding_method_counts)
        status = audit_summary.get("status")
        red_blue_mode = audit_summary.get("red_blue_mode")
        total_claims = self._int_or_zero(
            audit_summary.get("total_claims") or audit_summary.get("claim_count")
        )
        unsupported_claims = self._int_or_zero(
            audit_summary.get("unsupported_claims")
        )
        unsupported_rate = self._float_or_none(
            audit_summary.get("unsupported_claim_rate")
        )
        latency_seconds = self._float_or_none(audit_summary.get("latency_seconds"))

        claim_support_count = 0
        bound_claim_count_from_db = 0
        claim_retrieval_event_count = 0
        support_binding_method_counts: dict[str, int] = {}
        support_label_counts: dict[str, int] = {}
        embedding_provider_counts: dict[str, int] = {}
        mock_embedding_count = 0
        max_chunk_chars: int | None = None
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is not None:
            try:
                with sqlite3.connect(evidence_path) as evidence_conn:
                    evidence_conn.row_factory = sqlite3.Row
                    if _table_exists(evidence_conn, "claim_support"):
                        support_columns = _table_columns(evidence_conn, "claim_support")
                        claim_support_count = int(
                            evidence_conn.execute(
                                "SELECT COUNT(*) AS count FROM claim_support WHERE run_id = ?"
                                if "run_id" in support_columns
                                else "SELECT COUNT(*) AS count FROM claim_support",
                                (run_id,) if "run_id" in support_columns else (),
                            ).fetchone()["count"]
                            or 0
                        )
                        if "claim_id" in support_columns:
                            bound_claim_count_from_db = int(
                                evidence_conn.execute(
                                    "SELECT COUNT(DISTINCT claim_id) AS count FROM claim_support WHERE run_id = ?"
                                    if "run_id" in support_columns
                                    else "SELECT COUNT(DISTINCT claim_id) AS count FROM claim_support",
                                    (run_id,) if "run_id" in support_columns else (),
                                ).fetchone()["count"]
                                or 0
                            )
                        if "binding_method" in support_columns:
                            rows = evidence_conn.execute(
                                """
                                SELECT COALESCE(binding_method, 'unknown') AS key, COUNT(*) AS count
                                FROM claim_support
                                WHERE run_id = ?
                                GROUP BY COALESCE(binding_method, 'unknown')
                                """
                                if "run_id" in support_columns
                                else """
                                SELECT COALESCE(binding_method, 'unknown') AS key, COUNT(*) AS count
                                FROM claim_support
                                GROUP BY COALESCE(binding_method, 'unknown')
                                """,
                                (run_id,) if "run_id" in support_columns else (),
                            ).fetchall()
                            support_binding_method_counts = {
                                str(row["key"]): int(row["count"] or 0)
                                for row in rows
                            }
                        if "support_label" in support_columns:
                            rows = evidence_conn.execute(
                                """
                                SELECT COALESCE(support_label, 'unknown') AS key, COUNT(*) AS count
                                FROM claim_support
                                WHERE run_id = ?
                                GROUP BY COALESCE(support_label, 'unknown')
                                """
                                if "run_id" in support_columns
                                else """
                                SELECT COALESCE(support_label, 'unknown') AS key, COUNT(*) AS count
                                FROM claim_support
                                GROUP BY COALESCE(support_label, 'unknown')
                                """,
                                (run_id,) if "run_id" in support_columns else (),
                            ).fetchall()
                            support_label_counts = {
                                str(row["key"]): int(row["count"] or 0)
                                for row in rows
                            }
                    if _table_exists(evidence_conn, "retrieval_events"):
                        event_columns = _table_columns(evidence_conn, "retrieval_events")
                        query = "SELECT COUNT(*) AS count FROM retrieval_events WHERE task_id LIKE 'claim:%'"
                        params: tuple[Any, ...] = ()
                        if "run_id" in event_columns:
                            query += " AND run_id = ?"
                            params = (run_id,)
                        claim_retrieval_event_count = int(
                            evidence_conn.execute(query, params).fetchone()["count"] or 0
                        )
                    if _table_exists(evidence_conn, "chunk_embeddings"):
                        embedding_columns = _table_columns(evidence_conn, "chunk_embeddings")
                        if {"embedding_provider", "embedding_model"}.issubset(embedding_columns):
                            rows = evidence_conn.execute(
                                """
                                SELECT embedding_provider, embedding_model, COUNT(*) AS count
                                FROM chunk_embeddings
                                GROUP BY embedding_provider, embedding_model
                                """
                            ).fetchall()
                            for row in rows:
                                provider = str(row["embedding_provider"] or "unknown")
                                model = str(row["embedding_model"] or "unknown")
                                count = int(row["count"] or 0)
                                embedding_provider_counts[f"{provider}:{model}"] = count
                                if provider.startswith("mock") or model.startswith("mock"):
                                    mock_embedding_count += count
                    if _table_exists(evidence_conn, "evidence_chunks"):
                        row = evidence_conn.execute(
                            "SELECT MAX(LENGTH(text)) AS max_chars FROM evidence_chunks"
                        ).fetchone()
                        if row and row["max_chars"] is not None:
                            max_chunk_chars = int(row["max_chars"])
            except sqlite3.Error:
                logger.exception(
                    "failed_to_read_verification_summary",
                    extra={"run_id": run_id},
                )

        if total_claims == 0:
            total_claims = self._int_or_zero(audit_summary.get("claim_count"))
        bound_claims = self._int_or_zero(audit_summary.get("bound"))
        if bound_claims == 0 and bound_claim_count_from_db > 0:
            bound_claims = bound_claim_count_from_db
        if not has_audit_binding_method_counts:
            binding_method_counts = support_binding_method_counts

        return VerificationSummaryView(
            status=str(status) if status is not None else None,
            red_blue_mode=str(red_blue_mode) if red_blue_mode is not None else None,
            total_claims=total_claims,
            bound_claims=bound_claims,
            unsupported_claims=unsupported_claims,
            unsupported_claim_rate=unsupported_rate,
            claim_support_count=claim_support_count,
            claim_retrieval_event_count=claim_retrieval_event_count,
            max_chunk_chars=max_chunk_chars,
            binding_method_counts=binding_method_counts,
            support_label_counts=support_label_counts,
            embedding_provider_counts=embedding_provider_counts,
            mock_embedding_count=mock_embedding_count,
            latency_seconds=latency_seconds,
        )

    @staticmethod
    def _dict_int_counts(value: Any) -> dict[str, int]:
        if not isinstance(value, dict):
            return {}
        return {
            str(key): int(count or 0)
            for key, count in value.items()
            if isinstance(count, int | float)
        }

    @staticmethod
    def _int_or_zero(value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _get_run_sources(self, run_id: str, conn) -> list[RunSourceItemView]:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return self._get_persisted_run_sources(run_id, conn)
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                sources = self._get_document_sources(evidence_conn)
                evidence_sources = self._get_evidence_row_sources(evidence_conn)
        except sqlite3.Error:
            logger.exception("failed_to_read_run_sources", extra={"run_id": run_id})
            return self._get_persisted_run_sources(run_id, conn)

        by_key: dict[str, RunSourceItemView] = {}
        for source in sources:
            by_key[self._source_merge_key(source)] = source
        for source in evidence_sources:
            key = self._source_merge_key(source)
            existing = by_key.get(key)
            if existing is None:
                by_key[key] = source
                continue
            merged_task_ids = sorted(set(existing.task_ids) | set(source.task_ids))
            merged_coverage_ids = sorted(set(existing.coverage_ids) | set(source.coverage_ids))
            existing.evidence_count = max(existing.evidence_count, source.evidence_count)
            existing.citation_count = max(existing.citation_count, source.citation_count)
            existing.task_ids = merged_task_ids
            existing.coverage_ids = merged_coverage_ids
            if not existing.provider:
                existing.provider = source.provider
            if not existing.text_preview:
                existing.text_preview = source.text_preview
            metadata = dict(existing.metadata)
            metadata.update(source.metadata)
            existing.metadata = metadata
        merged_sources = sorted(
            by_key.values(),
            key=lambda item: (
                -item.citation_count,
                -item.evidence_count,
                item.title or item.url or item.run_source_id,
            ),
        )
        return merged_sources or self._get_persisted_run_sources(run_id, conn)

    def _get_discovery_sources(
        self,
        run_id: str,
        conn,
        run_sources: list[RunSourceItemView],
    ) -> list[DiscoverySourceItemView]:
        trace_payload = self._read_trace_payload(run_id, conn, "retrieval_trace.json")
        evidence_index = self._get_evidence_discovery_index(run_id, conn)
        source_index = {
            self._source_merge_key(source): source.run_source_id
            for source in run_sources
        }
        items: list[DiscoverySourceItemView] = []
        if isinstance(trace_payload, dict):
            for call in trace_payload.get("calls") or []:
                if not isinstance(call, dict):
                    continue
                task_id = str(call.get("task_id") or "")
                query = str(call.get("query") or "")
                coverage_ids = [
                    str(item) for item in call.get("coverage_ids") or []
                ]
                for result in call.get("results") or []:
                    if not isinstance(result, dict):
                        continue
                    url = str(result.get("url") or "")
                    title = str(result.get("title") or url or "Untitled source")
                    lookup = evidence_index.get((task_id, query, url), {})
                    origin = str(result.get("origin") or lookup.get("origin") or "unknown")
                    if origin == "external_search":
                        origin = "external_web"
                    source_key = url or str(result.get("document_id") or title)
                    items.append(
                        DiscoverySourceItemView(
                            candidate_source_id=(
                                "cand:"
                                + self._stable_hash("|".join([task_id, query, source_key]))
                            ),
                            discovery_stage=str(
                                result.get("discovery_stage")
                                or call.get("discovery_stage")
                                or "dag_research"
                            ),
                            task_id=task_id or None,
                            coverage_ids=coverage_ids
                            or list(lookup.get("coverage_ids") or []),
                            claim_id=(
                                str(result.get("claim_id") or call.get("claim_id"))
                                if result.get("claim_id") or call.get("claim_id")
                                else None
                            ),
                            query=query or None,
                            provider=lookup.get("provider"),
                            url=url or None,
                            title=title,
                            domain=self._domain_from_url(url),
                            rank=result.get("rank"),
                            score=result.get("score"),
                            source_family_hint=lookup.get("source_family"),
                            source_origin=origin,
                            decision="accepted",
                            decision_reason="selected_for_run_evidence",
                            fetch_status=(
                                "chunked"
                                if result.get("chunk_id") or result.get("document_id")
                                else "snippet"
                            ),
                            run_source_id=source_index.get(source_key),
                            metadata={
                                "external_invoked": bool(call.get("external_invoked")),
                                "workspace_result_count": call.get("workspace_result_count"),
                                "source_mode": call.get("source_mode"),
                            },
                        )
                    )
                items.extend(
                    self._candidate_failure_items_from_call(
                        call,
                        source_key_prefix="retrieval_failure",
                        default_stage="dag_research",
                    )
                )
        if not items:
            items = self._get_evidence_discovery_sources(run_id, conn, source_index)
        items.extend(self._get_provider_error_discovery_sources(run_id, conn))
        items.extend(
            self._get_trace_candidate_sources(
                run_id,
                conn,
                "gap_retrieval_trace.json",
                default_stage="coverage_gap_repair",
                source_key_prefix="gap_retrieval",
                source_index=source_index,
            )
        )
        items.extend(
            self._get_trace_candidate_sources(
                run_id,
                conn,
                "active_search_trace.json",
                default_stage="active_search",
                source_key_prefix="active_search",
                source_index=source_index,
            )
        )
        items.extend(
            self._get_trace_candidate_sources(
                run_id,
                conn,
                "iterative_retrieval_trace.json",
                default_stage="iterative_retrieval",
                source_key_prefix="iterative_retrieval",
                source_index=source_index,
            )
        )
        if not items:
            items = self._get_persisted_discovery_sources(run_id, conn)
        items = self._dedupe_discovery_items(items)
        return sorted(
            items,
            key=lambda item: (
                item.discovery_stage or "",
                item.task_id or "",
                item.claim_id or "",
                item.query or "",
                item.rank if item.rank is not None else 9999,
                item.title or item.url or "",
            ),
        )

    def _get_provider_error_discovery_sources(
        self,
        run_id: str,
        conn,
    ) -> list[DiscoverySourceItemView]:
        payload = self._read_trace_payload(run_id, conn, "provider_error_trace.json")
        if isinstance(payload, dict):
            raw_errors = payload.get("errors") or []
        elif isinstance(payload, list):
            raw_errors = payload
        else:
            raw_errors = []
        items: list[DiscoverySourceItemView] = []
        for index, error in enumerate(raw_errors):
            if not isinstance(error, dict):
                continue
            provider = str(error.get("provider") or "unknown")
            task_id = str(error.get("task_id") or "") or None
            query = str(error.get("query") or "") or None
            reason = str(
                error.get("error")
                or error.get("error_type")
                or error.get("message")
                or "provider_error"
            )
            source_key = "|".join(
                [
                    provider,
                    task_id or "",
                    query or "",
                    reason,
                    str(index),
                ]
            )
            items.append(
                DiscoverySourceItemView(
                    candidate_source_id="provider_error:"
                    + self._stable_hash(source_key),
                    discovery_stage="provider_diagnostic",
                    task_id=task_id,
                    coverage_ids=[
                        str(item) for item in error.get("coverage_ids") or []
                    ],
                    claim_id=(
                        str(error.get("claim_id")) if error.get("claim_id") else None
                    ),
                    query=query,
                    provider=provider,
                    url=None,
                    title=f"Provider error: {provider}",
                    domain=None,
                    rank=None,
                    score=None,
                    source_family_hint=None,
                    source_origin="external_web",
                    decision="fetch_failed",
                    decision_reason=reason,
                    fetch_status="provider_error",
                    run_source_id=None,
                    metadata={
                        key: value
                        for key, value in error.items()
                        if key not in {"provider", "task_id", "query", "coverage_ids"}
                    },
                )
            )
        return items

    def _get_trace_candidate_sources(
        self,
        run_id: str,
        conn,
        filename: str,
        *,
        default_stage: str,
        source_key_prefix: str,
        source_index: dict[str, str],
    ) -> list[DiscoverySourceItemView]:
        payload = self._read_trace_payload(run_id, conn, filename)
        calls = self._candidate_calls_from_payload(payload)
        items: list[DiscoverySourceItemView] = []
        for call_index, call in enumerate(calls):
            if not isinstance(call, dict):
                continue
            stage = str(call.get("discovery_stage") or default_stage)
            task_id = str(call.get("task_id") or "") or None
            claim_id = str(call.get("claim_id") or "") or None
            query = str(call.get("query") or call.get("search_query") or "") or None
            provider = (
                str(call.get("provider") or call.get("search_provider") or "")
                or None
            )
            coverage_ids = [str(item) for item in call.get("coverage_ids") or []]
            raw_candidates = []
            for key in (
                "results",
                "candidates",
                "candidate_sources",
                "sources",
                "urls",
            ):
                value = call.get(key)
                if isinstance(value, list):
                    raw_candidates.extend(value)
            for candidate_index, raw_candidate in enumerate(raw_candidates):
                candidate = self._normalize_candidate_record(raw_candidate)
                if candidate is None:
                    continue
                url = candidate.get("url")
                title = candidate.get("title") or url or "Untitled candidate"
                decision = str(
                    candidate.get("decision")
                    or candidate.get("status")
                    or "accepted"
                )
                decision = self._normalize_candidate_decision(decision)
                fetch_status = candidate.get("fetch_status") or candidate.get(
                    "retrieval_status"
                )
                source_key = url or title or f"{call_index}:{candidate_index}"
                items.append(
                    DiscoverySourceItemView(
                        candidate_source_id=(
                            f"{source_key_prefix}:"
                            + self._stable_hash(
                                "|".join(
                                    [
                                        stage,
                                        task_id or "",
                                        claim_id or "",
                                        query or "",
                                        source_key,
                                        str(candidate_index),
                                    ]
                                )
                            )
                        ),
                        discovery_stage=stage,
                        task_id=task_id,
                        coverage_ids=[
                            str(item)
                            for item in candidate.get("coverage_ids") or coverage_ids
                        ],
                        claim_id=claim_id
                        or (
                            str(candidate.get("claim_id"))
                            if candidate.get("claim_id")
                            else None
                        ),
                        query=str(candidate.get("query") or query or "") or None,
                        provider=str(candidate.get("provider") or provider or "")
                        or None,
                        url=url,
                        title=title,
                        domain=candidate.get("domain") or self._domain_from_url(url),
                        rank=candidate.get("rank"),
                        score=candidate.get("score"),
                        source_family_hint=candidate.get("source_family")
                        or candidate.get("source_family_hint"),
                        source_origin=str(candidate.get("source_origin") or stage),
                        decision=decision,
                        decision_reason=candidate.get("decision_reason")
                        or candidate.get("failure_reason")
                        or candidate.get("reason")
                        or candidate.get("error"),
                        fetch_status=str(fetch_status) if fetch_status else None,
                        run_source_id=(
                            str(candidate.get("run_source_id"))
                            if candidate.get("run_source_id")
                            else source_index.get(url or title or "")
                        ),
                        metadata={
                            key: value
                            for key, value in candidate.items()
                            if key
                            not in {
                                "url",
                                "title",
                                "domain",
                                "rank",
                                "score",
                                "source_family",
                                "source_family_hint",
                                "source_origin",
                                "decision",
                                "status",
                                "decision_reason",
                                "failure_reason",
                                "reason",
                                "error",
                                "fetch_status",
                                "retrieval_status",
                                "provider",
                                "query",
                                "coverage_ids",
                                "claim_id",
                                "run_source_id",
                                "evidence_ids",
                                "source_stage",
                            }
                        },
                    )
                )
            items.extend(
                self._candidate_failure_items_from_call(
                    call,
                    source_key_prefix=source_key_prefix,
                    default_stage=stage,
                )
            )
        return items

    def _candidate_failure_items_from_call(
        self,
        call: dict,
        *,
        source_key_prefix: str,
        default_stage: str,
    ) -> list[DiscoverySourceItemView]:
        raw_failures = []
        for key in (
            "failures",
            "failed_urls",
            "fetch_failures",
            "parse_failures",
            "rejected",
            "rejections",
            "duplicates",
            "policy_blocked",
            "blocked",
            "errors",
        ):
            value = call.get(key)
            if isinstance(value, list):
                raw_failures.extend((key, item) for item in value)
        items: list[DiscoverySourceItemView] = []
        for index, (failure_kind, raw_failure) in enumerate(raw_failures):
            failure = self._normalize_candidate_record(raw_failure)
            if failure is None:
                continue
            stage = str(failure.get("discovery_stage") or default_stage)
            task_id = str(failure.get("task_id") or call.get("task_id") or "") or None
            claim_id = str(failure.get("claim_id") or call.get("claim_id") or "") or None
            query = str(
                failure.get("query")
                or call.get("query")
                or call.get("search_query")
                or ""
            ) or None
            provider = str(
                failure.get("provider")
                or call.get("provider")
                or call.get("search_provider")
                or ""
            ) or None
            url = failure.get("url")
            reason = (
                failure.get("decision_reason")
                or failure.get("failure_reason")
                or failure.get("reason")
                or failure.get("error")
                or failure_kind
            )
            decision = failure.get("decision") or failure.get("status")
            if not decision:
                decision = self._decision_from_failure_kind(failure_kind, reason)
            decision = self._normalize_candidate_decision(str(decision))
            fetch_status = (
                failure.get("fetch_status")
                or failure.get("parse_status")
                or failure.get("status")
                or decision
            )
            source_key = url or failure.get("title") or str(reason) or str(index)
            items.append(
                DiscoverySourceItemView(
                    candidate_source_id=(
                        f"{source_key_prefix}_failure:"
                        + self._stable_hash(
                            "|".join(
                                [
                                    stage,
                                    task_id or "",
                                    claim_id or "",
                                    query or "",
                                    source_key,
                                    str(index),
                                ]
                            )
                        )
                    ),
                    discovery_stage=stage,
                    task_id=task_id,
                    coverage_ids=[
                        str(item)
                        for item in failure.get("coverage_ids")
                        or call.get("coverage_ids")
                        or []
                    ],
                    claim_id=claim_id,
                    query=query,
                    provider=provider,
                    url=url,
                    title=failure.get("title") or url or str(reason),
                    domain=failure.get("domain") or self._domain_from_url(url),
                    rank=failure.get("rank"),
                    score=failure.get("score"),
                    source_family_hint=failure.get("source_family")
                    or failure.get("source_family_hint"),
                    source_origin=str(failure.get("source_origin") or stage),
                    decision=decision,
                    decision_reason=str(reason) if reason else None,
                    fetch_status=str(fetch_status) if fetch_status else None,
                    run_source_id=None,
                    metadata={
                        "failure_kind": failure_kind,
                        **{
                            key: value
                            for key, value in failure.items()
                            if key
                            not in {
                                "url",
                                "title",
                                "domain",
                                "rank",
                                "score",
                                "source_family",
                                "source_family_hint",
                                "source_origin",
                                "decision",
                                "status",
                                "decision_reason",
                                "failure_reason",
                                "reason",
                                "error",
                                "fetch_status",
                                "parse_status",
                                "provider",
                                "query",
                                "coverage_ids",
                                "claim_id",
                            }
                        },
                    },
                )
            )
        return items

    def _candidate_calls_from_payload(self, payload) -> list[dict]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if not isinstance(payload, dict):
            return []
        calls: list[dict] = []
        for key in (
            "calls",
            "searches",
            "queries",
            "rounds",
            "records",
            "events",
            "items",
            "active_searches",
            "iterative_retrievals",
        ):
            value = payload.get(key)
            if isinstance(value, list):
                calls.extend(item for item in value if isinstance(item, dict))
        for round_item in payload.get("rounds") or []:
            if not isinstance(round_item, dict):
                continue
            round_index = round_item.get("round_index")
            for claim_record in round_item.get("claim_records") or []:
                if not isinstance(claim_record, dict):
                    continue
                calls.append(
                    {
                        **claim_record,
                        "round_index": round_index,
                    }
                )
        if not calls and any(
            isinstance(payload.get(key), list)
            for key in ("results", "candidates", "sources", "failures", "errors")
        ):
            calls.append(payload)
        return calls

    @staticmethod
    def _normalize_candidate_record(value) -> dict | None:
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return {"url": value}
        return None

    @staticmethod
    def _normalize_candidate_decision(value: str) -> str:
        normalized = value.strip().lower()
        if normalized in {"ok", "success", "selected", "used", "written"}:
            return "accepted"
        if normalized in {"failed", "error", "fetch_error", "timeout"}:
            return "fetch_failed"
        if normalized in {"parse_error", "parser_error"}:
            return "parse_failed"
        if normalized in {"blocked", "policy"}:
            return "policy_blocked"
        return normalized or "accepted"

    @staticmethod
    def _decision_from_failure_kind(failure_kind: str, reason) -> str:
        key = failure_kind.lower()
        text = str(reason or "").lower()
        if "duplicate" in key or "duplicate" in text:
            return "duplicate"
        if "policy" in key or "blocked" in key or "policy" in text:
            return "policy_blocked"
        if "parse" in key or "parse" in text:
            return "parse_failed"
        if "reject" in key:
            return "rejected"
        return "fetch_failed"

    @staticmethod
    def _dedupe_discovery_items(
        items: list[DiscoverySourceItemView],
    ) -> list[DiscoverySourceItemView]:
        deduped: dict[tuple[str, str, str, str, str], DiscoverySourceItemView] = {}
        for item in items:
            key = (
                item.discovery_stage,
                item.task_id or "",
                item.claim_id or "",
                item.query or "",
                item.url or item.title or item.candidate_source_id,
            )
            existing = deduped.get(key)
            if existing is None:
                deduped[key] = item
                continue
            if existing.decision == "accepted" and item.decision != "accepted":
                deduped[key] = item
        return list(deduped.values())

    def _sync_source_lifecycle_tables(
        self,
        *,
        workspace_id: str,
        run_id: str,
        sources: list[RunSourceItemView],
        discovery: list[DiscoverySourceItemView],
        conn,
    ) -> None:
        if sources and _table_exists(conn, "research_run_sources"):
            now = self._utc_now_iso()
            source_columns = _table_columns(conn, "research_run_sources")
            conn.execute(
                "DELETE FROM research_run_sources WHERE workspace_id = ? AND research_run_id = ?",
                (workspace_id, run_id),
            )
            for source in sources:
                values = {
                    "run_source_id": source.run_source_id,
                    "workspace_id": workspace_id,
                    "research_run_id": run_id,
                    "document_id": source.document_id,
                    "source_origin": source.source_origin,
                    "source_family": source.source_family,
                    "url": source.url,
                    "canonical_url": source.canonical_url,
                    "title": source.title,
                    "domain": source.domain,
                    "provider": source.provider,
                    "fetch_status": source.fetch_status,
                    "parse_status": source.parse_status,
                    "chunk_count": source.chunk_count,
                    "evidence_count": source.evidence_count,
                    "citation_count": source.citation_count,
                    "task_ids_json": self._json_dump(source.task_ids),
                    "coverage_ids_json": self._json_dump(source.coverage_ids),
                    "quality_score": source.quality_score,
                    "credibility_score": source.credibility_score,
                    "freshness_score": source.freshness_score,
                    "citation_safe": 1 if source.citation_safe else 0,
                    "verified": 1 if source.verified else 0,
                    "verified_claim_ids_json": self._json_dump(
                        source.verified_claim_ids
                    ),
                    "verified_chunk_ids_json": self._json_dump(
                        source.verified_chunk_ids
                    ),
                    "trust_score": source.trust_score,
                    "promotion_status": source.promotion_status,
                    "text_preview": source.text_preview,
                    "metadata_json": self._json_dump(source.metadata),
                    "created_at": now,
                    "updated_at": now,
                }
                insert_columns = [
                    column for column in values if column in source_columns
                ]
                placeholders = ", ".join("?" for _ in insert_columns)
                conn.execute(
                    f"""
                    INSERT INTO research_run_sources (
                        {", ".join(insert_columns)}
                    ) VALUES ({placeholders})
                    """,
                    tuple(values[column] for column in insert_columns),
                )

        if discovery and _table_exists(conn, "research_candidate_sources"):
            now = self._utc_now_iso()
            candidate_columns = _table_columns(conn, "research_candidate_sources")
            conn.execute(
                "DELETE FROM research_candidate_sources WHERE workspace_id = ? AND research_run_id = ?",
                (workspace_id, run_id),
            )
            for item in discovery:
                values = {
                    "candidate_source_id": item.candidate_source_id,
                    "workspace_id": workspace_id,
                    "research_run_id": run_id,
                    "discovery_stage": item.discovery_stage,
                    "task_id": item.task_id,
                    "coverage_ids_json": self._json_dump(item.coverage_ids),
                    "claim_id": item.claim_id,
                    "query": item.query,
                    "provider": item.provider,
                    "url": item.url,
                    "title": item.title,
                    "domain": item.domain,
                    "rank": item.rank,
                    "score": item.score,
                    "source_family_hint": item.source_family_hint,
                    "source_origin": item.source_origin,
                    "decision": item.decision,
                    "decision_reason": item.decision_reason,
                    "fetch_status": item.fetch_status,
                    "run_source_id": item.run_source_id,
                    "metadata_json": self._json_dump(item.metadata),
                    "discovered_at": now,
                    "updated_at": now,
                }
                insert_columns = [
                    column for column in values if column in candidate_columns
                ]
                placeholders = ", ".join("?" for _ in insert_columns)
                conn.execute(
                    f"""
                    INSERT INTO research_candidate_sources (
                        {", ".join(insert_columns)}
                    ) VALUES ({placeholders})
                    """,
                    tuple(values[column] for column in insert_columns),
                )

    def _get_persisted_run_sources(
        self,
        run_id: str,
        conn,
    ) -> list[RunSourceItemView]:
        if not _table_exists(conn, "research_run_sources"):
            return []
        rows = conn.execute(
            """
            SELECT *
            FROM research_run_sources
            WHERE research_run_id = ?
            ORDER BY citation_count DESC, evidence_count DESC, title
            """,
            (run_id,),
        ).fetchall()
        columns = _table_columns(conn, "research_run_sources")
        return [
            RunSourceItemView(
                run_source_id=str(row["run_source_id"]),
                document_id=str(row["document_id"]) if row["document_id"] else None,
                source_origin=str(row["source_origin"]),
                source_family=str(row["source_family"]) if row["source_family"] else None,
                url=str(row["url"]) if row["url"] else None,
                canonical_url=(
                    str(row["canonical_url"]) if row["canonical_url"] else None
                ),
                title=str(row["title"]) if row["title"] else None,
                domain=str(row["domain"]) if row["domain"] else None,
                provider=str(row["provider"]) if row["provider"] else None,
                fetch_status=str(row["fetch_status"] or "unknown"),
                parse_status=str(row["parse_status"] or "unknown"),
                chunk_count=int(row["chunk_count"] or 0),
                evidence_count=int(row["evidence_count"] or 0),
                citation_count=int(row["citation_count"] or 0),
                task_ids=[
                    str(item)
                    for item in self._json_load(row["task_ids_json"], [])
                ],
                coverage_ids=[
                    str(item)
                    for item in self._json_load(row["coverage_ids_json"], [])
                ],
                quality_score=row["quality_score"],
                credibility_score=row["credibility_score"],
                freshness_score=row["freshness_score"],
                citation_safe=bool(row["citation_safe"]),
                verified=bool(row["verified"]) if "verified" in columns else False,
                verified_claim_ids=(
                    [
                        str(item)
                        for item in self._json_load(
                            row["verified_claim_ids_json"], []
                        )
                    ]
                    if "verified_claim_ids_json" in columns
                    else []
                ),
                verified_chunk_ids=(
                    [
                        str(item)
                        for item in self._json_load(
                            row["verified_chunk_ids_json"], []
                        )
                    ]
                    if "verified_chunk_ids_json" in columns
                    else []
                ),
                trust_score=(
                    row["trust_score"] if "trust_score" in columns else None
                ),
                promotion_status=str(row["promotion_status"] or "not_promoted"),
                text_preview=str(row["text_preview"]) if row["text_preview"] else None,
                metadata=self._json_load(row["metadata_json"], {}),
            )
            for row in rows
        ]

    def _get_persisted_discovery_sources(
        self,
        run_id: str,
        conn,
    ) -> list[DiscoverySourceItemView]:
        if not _table_exists(conn, "research_candidate_sources"):
            return []
        rows = conn.execute(
            """
            SELECT *
            FROM research_candidate_sources
            WHERE research_run_id = ?
            ORDER BY COALESCE(task_id, ''), COALESCE(query, ''), COALESCE(rank, 9999), title
            """,
            (run_id,),
        ).fetchall()
        columns = _table_columns(conn, "research_candidate_sources")
        return [
            DiscoverySourceItemView(
                candidate_source_id=str(row["candidate_source_id"]),
                discovery_stage=(
                    str(row["discovery_stage"])
                    if "discovery_stage" in columns and row["discovery_stage"]
                    else "dag_research"
                ),
                task_id=str(row["task_id"]) if row["task_id"] else None,
                coverage_ids=[
                    str(item)
                    for item in self._json_load(row["coverage_ids_json"], [])
                ],
                claim_id=(
                    str(row["claim_id"])
                    if "claim_id" in columns and row["claim_id"]
                    else None
                ),
                query=str(row["query"]) if row["query"] else None,
                provider=str(row["provider"]) if row["provider"] else None,
                url=str(row["url"]) if row["url"] else None,
                title=str(row["title"]) if row["title"] else None,
                domain=str(row["domain"]) if row["domain"] else None,
                rank=int(row["rank"]) if row["rank"] is not None else None,
                score=float(row["score"]) if row["score"] is not None else None,
                source_family_hint=(
                    str(row["source_family_hint"])
                    if row["source_family_hint"]
                    else None
                ),
                source_origin=str(row["source_origin"] or "unknown"),
                decision=str(row["decision"] or "accepted"),
                decision_reason=(
                    str(row["decision_reason"]) if row["decision_reason"] else None
                ),
                fetch_status=str(row["fetch_status"]) if row["fetch_status"] else None,
                run_source_id=(
                    str(row["run_source_id"]) if row["run_source_id"] else None
                ),
                metadata=self._json_load(row["metadata_json"], {}),
            )
            for row in rows
        ]

    def _apply_promotion_status(
        self,
        workspace_id: str,
        sources: list[RunSourceItemView],
        conn,
    ) -> None:
        if not sources or not _table_exists(conn, "workspace_sources"):
            return
        rows = conn.execute(
            """
            SELECT workspace_source_id, source_locator_json
            FROM workspace_sources
            WHERE workspace_id = ? AND business_status != 'deleted'
            """,
            (workspace_id,),
        ).fetchall()
        promoted_by_url: dict[str, str] = {}
        for row in rows:
            locator = self._json_load(row["source_locator_json"], {})
            url = self._normalize_url(
                str(locator.get("url") or locator.get("canonical_url") or "")
            )
            if url and url not in promoted_by_url:
                promoted_by_url[url] = str(row["workspace_source_id"])
        for source in sources:
            url = self._normalize_url(source.canonical_url or source.url or "")
            workspace_source_id = promoted_by_url.get(url)
            if not workspace_source_id:
                continue
            source.promotion_status = "promoted"
            metadata = dict(source.metadata)
            metadata["promoted_workspace_source_id"] = workspace_source_id
            source.metadata = metadata

    def _apply_verified_source_status(
        self,
        run_id: str,
        sources: list[RunSourceItemView],
        conn,
    ) -> None:
        if not sources:
            return
        source_index = self._run_source_index(sources)
        verified_by_key = self._verified_sources_from_claim_support(run_id, conn)
        verified_by_key.update(self._verified_sources_from_red_blue_audit(run_id, conn))
        for key, status in verified_by_key.items():
            source = source_index.get(key) or source_index.get(self._normalize_url(key))
            if source is None:
                continue
            source.verified = True
            source.verified_claim_ids = sorted(
                set(source.verified_claim_ids)
                | {str(item) for item in status.get("claim_ids", [])}
            )
            source.verified_chunk_ids = sorted(
                set(source.verified_chunk_ids)
                | {str(item) for item in status.get("chunk_ids", [])}
            )
            scores = [
                float(item)
                for item in status.get("scores", [])
                if isinstance(item, int | float)
            ]
            if scores:
                source.trust_score = max(scores)
            metadata = dict(source.metadata)
            metadata["verified"] = True
            metadata["verified_claim_ids"] = source.verified_claim_ids
            metadata["verified_chunk_ids"] = source.verified_chunk_ids
            if source.trust_score is not None:
                metadata["trust_score"] = source.trust_score
            source.metadata = metadata

    def _verified_sources_from_claim_support(
        self,
        run_id: str,
        conn,
    ) -> dict[str, dict[str, list]]:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return {}
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not (
                    _table_exists(evidence_conn, "claim_support")
                    and _table_exists(evidence_conn, "evidence_chunks")
                    and _table_exists(evidence_conn, "documents")
                ):
                    return {}
                rows = evidence_conn.execute(
                    """
                    SELECT
                        cs.claim_id,
                        cs.chunk_id,
                        cs.support_label,
                        cs.support_score,
                        ec.document_id,
                        d.canonical_url,
                        d.original_url,
                        d.title
                    FROM claim_support cs
                    JOIN evidence_chunks ec ON ec.chunk_id = cs.chunk_id
                    JOIN documents d ON d.document_id = ec.document_id
                    WHERE cs.run_id = ?
                    """,
                    (run_id,),
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_verified_sources", extra={"run_id": run_id})
            return {}
        verified: dict[str, dict[str, list]] = {}
        for row in rows:
            label = str(row["support_label"] or "").lower()
            if label not in {"support", "supports", "supported", "entails"}:
                continue
            for key in {
                str(row["document_id"] or ""),
                self._normalize_url(str(row["canonical_url"] or "")),
                self._normalize_url(str(row["original_url"] or "")),
                str(row["title"] or ""),
            }:
                if not key:
                    continue
                status = verified.setdefault(
                    key,
                    {"claim_ids": [], "chunk_ids": [], "scores": []},
                )
                status["claim_ids"].append(str(row["claim_id"]))
                status["chunk_ids"].append(str(row["chunk_id"]))
                if row["support_score"] is not None:
                    status["scores"].append(float(row["support_score"]))
        return verified

    def _verified_sources_from_red_blue_audit(
        self,
        run_id: str,
        conn,
    ) -> dict[str, dict[str, list]]:
        payload = self._read_trace_payload(run_id, conn, "red_blue_audit.json")
        if not isinstance(payload, dict):
            return {}
        verified: dict[str, dict[str, list]] = {}
        raw_items = []
        for key in (
            "verified_sources",
            "verified_evidence",
            "source_verifications",
            "claim_results",
            "claims",
        ):
            value = payload.get(key)
            if isinstance(value, list):
                raw_items.extend(value)
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            verdict = str(
                item.get("verdict")
                or item.get("status")
                or item.get("support_label")
                or ""
            ).lower()
            if verdict and verdict not in {
                "verified",
                "supported",
                "support",
                "pass",
                "accepted",
            }:
                continue
            keys = {
                str(item.get("run_source_id") or ""),
                str(item.get("document_id") or ""),
                self._normalize_url(
                    str(item.get("canonical_url") or item.get("url") or "")
                ),
                str(item.get("title") or ""),
            }
            for key in keys:
                if not key:
                    continue
                status = verified.setdefault(
                    key,
                    {"claim_ids": [], "chunk_ids": [], "scores": []},
                )
                if item.get("claim_id"):
                    status["claim_ids"].append(str(item["claim_id"]))
                for chunk_id in item.get("chunk_ids") or (
                    [item.get("chunk_id")] if item.get("chunk_id") else []
                ):
                    status["chunk_ids"].append(str(chunk_id))
                score = item.get("score") or item.get("support_score")
                if isinstance(score, int | float):
                    status["scores"].append(float(score))
        return verified

    def _get_evidence_discovery_sources(
        self,
        run_id: str,
        conn,
        source_index: dict[str, str],
    ) -> list[DiscoverySourceItemView]:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return []
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not _table_exists(evidence_conn, "evidence"):
                    return []
                rows = evidence_conn.execute(
                    """
                    SELECT task_id, query, source_url, title, search_provider,
                           MAX(score) AS score,
                           GROUP_CONCAT(metadata, '\n') AS metadata_lines
                    FROM evidence
                    GROUP BY task_id, query, source_url, title, search_provider
                    ORDER BY task_id, query, title
                    """
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_discovery_from_evidence", extra={"run_id": run_id})
            return []
        items: list[DiscoverySourceItemView] = []
        for row in rows:
            metadata = self._merge_metadata_lines(row["metadata_lines"])
            url = row["source_url"]
            origin = str(metadata.get("origin") or "unknown")
            if origin == "external_search":
                origin = "external_web"
            source_key = url or row["title"] or ""
            items.append(
                DiscoverySourceItemView(
                    candidate_source_id=(
                        "cand:"
                        + self._stable_hash(
                            "|".join([
                                str(row["task_id"] or ""),
                                str(row["query"] or ""),
                                str(source_key),
                            ])
                        )
                    ),
                    task_id=row["task_id"],
                    coverage_ids=[
                        str(item) for item in metadata.get("coverage_ids") or []
                    ],
                    query=row["query"],
                    provider=row["search_provider"],
                    url=url,
                    title=row["title"] or url or "Untitled source",
                    domain=self._domain_from_url(url),
                    score=row["score"],
                    source_family_hint=metadata.get("source_family"),
                    source_origin=origin,
                    decision="accepted",
                    decision_reason="selected_for_run_evidence",
                    fetch_status="snippet",
                    run_source_id=source_index.get(source_key),
                )
            )
        return items

    def _get_source_route_items(
        self,
        run_id: str,
        conn,
    ) -> list[SourceRoutingItemView]:
        payload = self._read_trace_payload(run_id, conn, "source_routing_trace.json")
        if not isinstance(payload, dict):
            return []
        routes = payload.get("routes")
        if not isinstance(routes, list):
            return []
        items: list[SourceRoutingItemView] = []
        for index, route in enumerate(routes, start=1):
            if not isinstance(route, dict):
                continue
            policy = route.get("source_policy")
            policy = policy if isinstance(policy, dict) else {}
            task_id = str(route.get("task_id") or "")
            query = str(route.get("query") or "")
            route_key = "|".join([task_id, query, str(index)])
            items.append(
                SourceRoutingItemView(
                    route_id="route:" + self._stable_hash(route_key),
                    task_id=task_id or None,
                    coverage_ids=[
                        str(item) for item in route.get("coverage_ids") or []
                    ],
                    query=query or None,
                    source_mode=route.get("source_mode"),
                    workspace_allowed=self._optional_bool(
                        route.get("workspace_allowed")
                    ),
                    external_allowed=self._optional_bool(
                        route.get("external_allowed")
                    ),
                    external_invoked=self._optional_bool(
                        route.get("external_invoked")
                    ),
                    external_strategy=route.get("external_strategy"),
                    workspace_result_count=int(
                        route.get("workspace_result_count") or 0
                    ),
                    final_result_count=int(route.get("final_result_count") or 0),
                    preferred_source_families=[
                        str(item)
                        for item in (
                            route.get("preferred_source_families")
                            or policy.get("preferred_source_families")
                            or []
                        )
                    ],
                    allowed_source_families=[
                        str(item)
                        for item in policy.get("allowed_source_families") or []
                    ],
                    excluded_source_families=[
                        str(item)
                        for item in policy.get("excluded_source_families") or []
                    ],
                    workspace_error=(
                        str(route.get("workspace_error"))
                        if route.get("workspace_error") is not None
                        else None
                    ),
                    latency_ms=route.get("latency_ms"),
                    metadata={
                        "external_reason": route.get("external_reason"),
                        "requested_allowed_document_ids": route.get(
                            "requested_allowed_document_ids"
                        )
                        or [],
                        "frozen_document_ids": route.get("frozen_document_ids") or [],
                        "policy_name": policy.get("policy_name"),
                        "retrieval_mode": policy.get("retrieval_mode"),
                        "min_source_constraint_score": policy.get(
                            "min_source_constraint_score"
                        ),
                    },
                )
            )
        return sorted(
            items,
            key=lambda item: (item.task_id or "", item.query or "", item.route_id),
        )

    def _get_source_scope_enforcement(
        self,
        run_id: str,
        conn,
        routes: list[SourceRoutingItemView],
        discovery: list[DiscoverySourceItemView],
    ) -> SourceScopeEnforcementView:
        config = self._read_trace_payload(
            run_id,
            conn,
            "canonical_effective_config.json",
        )
        config = config if isinstance(config, dict) else {}
        source_scope = config.get("source_scope")
        source_mode = config.get("source_mode")
        if source_mode is None and routes:
            source_mode = routes[0].source_mode

        allowed_families: set[str] = set()
        excluded_families: set[str] = set()
        frozen_document_ids: set[str] = set()
        selected_document_ids: set[str] = set()

        for route in routes:
            allowed_families.update(route.allowed_source_families)
            excluded_families.update(route.excluded_source_families)
            frozen_document_ids.update(
                str(item)
                for item in route.metadata.get("frozen_document_ids", [])
                if str(item)
            )
            selected_document_ids.update(
                str(item)
                for item in route.metadata.get("requested_allowed_document_ids", [])
                if str(item)
            )

        policy_blocked = sum(
            1 for item in discovery if item.decision == "policy_blocked"
        )
        rejected = sum(1 for item in discovery if item.decision == "rejected")
        duplicate = sum(1 for item in discovery if item.decision == "duplicate")
        external_allowed = sum(1 for route in routes if route.external_allowed is True)
        external_invoked = sum(1 for route in routes if route.external_invoked is True)
        warnings: list[str] = []
        if routes and external_allowed > 0 and external_invoked == 0:
            warnings.append("external_allowed_but_never_invoked")
        if source_mode == "workspace_only" and external_invoked > 0:
            warnings.append("workspace_only_external_invoked")
        if policy_blocked > 0:
            warnings.append("policy_blocked_candidates_present")

        return SourceScopeEnforcementView(
            source_scope=str(source_scope) if source_scope is not None else None,
            source_mode=str(source_mode) if source_mode is not None else None,
            route_count=len(routes),
            workspace_allowed_route_count=sum(
                1 for route in routes if route.workspace_allowed is True
            ),
            external_allowed_route_count=external_allowed,
            external_invoked_route_count=external_invoked,
            external_suppressed_route_count=max(0, external_allowed - external_invoked),
            workspace_result_count=sum(route.workspace_result_count for route in routes),
            final_result_count=sum(route.final_result_count for route in routes),
            policy_blocked_candidate_count=policy_blocked,
            rejected_candidate_count=rejected,
            duplicate_candidate_count=duplicate,
            allowed_source_families=sorted(allowed_families),
            excluded_source_families=sorted(excluded_families),
            frozen_document_count=len(frozen_document_ids),
            selected_document_count=len(selected_document_ids),
            warnings=warnings,
        )

    def _get_claim_evidence_items(
        self,
        run_id: str,
        conn,
        run_sources: list[RunSourceItemView],
    ) -> list[ClaimEvidenceMapItemView]:
        support_set_items = self._get_claim_support_set_items(
            run_id,
            conn,
            run_sources,
        )
        if support_set_items:
            return support_set_items
        claim_support_items = self._get_claim_support_items(
            run_id,
            conn,
            run_sources,
        )
        if claim_support_items:
            return claim_support_items
        payload = self._read_trace_payload(run_id, conn, "claim_evidence_outline.json")
        if not isinstance(payload, dict):
            return []
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            return []
        evidence_ids = sorted(
            {
                parsed_id
                for item in raw_items
                if isinstance(item, dict)
                for evidence_ref in item.get("evidence_ids") or []
                for parsed_id in [self._parse_evidence_ref(evidence_ref)]
                if parsed_id is not None
            }
        )
        evidence_rows = self._get_evidence_rows_by_ids(run_id, conn, evidence_ids)
        source_index = self._run_source_index(run_sources)
        items: list[ClaimEvidenceMapItemView] = []
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                continue
            claim_evidence_refs = [
                str(ref) for ref in raw_item.get("evidence_ids") or []
            ]
            row_ids = [
                parsed_id
                for ref in claim_evidence_refs
                for parsed_id in [self._parse_evidence_ref(ref)]
                if parsed_id is not None
            ]
            rows = [
                evidence_rows[evidence_id]
                for evidence_id in row_ids
                if evidence_id in evidence_rows
            ]
            chunk_ids = [
                str(chunk_id)
                for chunk_id in raw_item.get("chunk_ids") or []
                if str(chunk_id)
            ]
            items.append(
                ClaimEvidenceMapItemView(
                    claim_id=str(raw_item.get("claim_id") or ""),
                    claim_text=str(raw_item.get("claim_text") or ""),
                    action=(
                        str(raw_item.get("action"))
                        if raw_item.get("action") is not None
                        else None
                    ),
                    risk_level=(
                        str(raw_item.get("risk_level"))
                        if raw_item.get("risk_level") is not None
                        else None
                    ),
                    confidence=(
                        str(raw_item.get("confidence"))
                        if raw_item.get("confidence") is not None
                        else None
                    ),
                    coverage_ids=[
                        str(item) for item in raw_item.get("coverage_ids") or []
                    ],
                    evidence_ids=claim_evidence_refs,
                    chunk_ids=chunk_ids,
                    citation_markers=[
                        str(item) for item in raw_item.get("citation_markers") or []
                    ],
                    sources=self._source_refs_for_evidence_rows(rows, source_index),
                    source_count=len(
                        {
                            self._evidence_row_source_key(row)
                            for row in rows
                            if self._evidence_row_source_key(row)
                        }
                    ),
                    insufficient_source_count=(
                        1 if not rows or raw_item.get("action") == "mark_uncertain" else 0
                    ),
                    red_blue_flagged=bool(
                        raw_item.get("red_blue_flagged")
                        or raw_item.get("verifier_flagged")
                    ),
                    metadata={
                        "section_hint": raw_item.get("section_hint"),
                        "rationale": raw_item.get("rationale"),
                        "required_evidence_count": raw_item.get(
                            "required_evidence_count"
                        ),
                    },
                )
            )
        return items

    def _get_claim_support_set_items(
        self,
        run_id: str,
        conn,
        run_sources: list[RunSourceItemView],
    ) -> list[ClaimEvidenceMapItemView]:
        payload = self._read_trace_payload(run_id, conn, "claim_support_sets.json")
        if not isinstance(payload, dict):
            return []
        raw_sets = payload.get("support_sets")
        if not isinstance(raw_sets, list):
            return []
        source_index = self._run_source_index(run_sources)
        items: list[ClaimEvidenceMapItemView] = []
        for raw_set in raw_sets:
            if not isinstance(raw_set, dict):
                continue
            primary_chunk_ids = self._string_list(raw_set.get("primary_chunk_ids"))
            supporting_chunk_ids = self._string_list(
                raw_set.get("supporting_chunk_ids")
            )
            context_chunk_ids = self._string_list(raw_set.get("context_chunk_ids"))
            structured_chunk_ids = self._string_list(
                raw_set.get("structured_chunk_ids")
            )
            contradicting_chunk_ids = self._string_list(
                raw_set.get("contradicting_chunk_ids")
            )
            chunk_ids = sorted(
                set(
                    primary_chunk_ids
                    + supporting_chunk_ids
                    + context_chunk_ids
                    + structured_chunk_ids
                    + contradicting_chunk_ids
                )
            )
            document_ids = self._string_list(raw_set.get("document_ids"))
            sources = self._source_refs_for_document_or_chunk_ids(
                run_id,
                conn,
                chunk_ids,
                document_ids,
                source_index,
            )
            items.append(
                ClaimEvidenceMapItemView(
                    claim_id=str(raw_set.get("claim_id") or ""),
                    claim_text=str(raw_set.get("claim_text") or ""),
                    support_set_id=(
                        str(raw_set.get("support_set_id"))
                        if raw_set.get("support_set_id") is not None
                        else None
                    ),
                    claim_type=(
                        str(raw_set.get("claim_type"))
                        if raw_set.get("claim_type") is not None
                        else None
                    ),
                    support_status=(
                        str(raw_set.get("support_status"))
                        if raw_set.get("support_status") is not None
                        else None
                    ),
                    confidence=(
                        str(raw_set.get("confidence"))
                        if raw_set.get("confidence") is not None
                        else None
                    ),
                    coverage_ids=self._string_list(raw_set.get("coverage_ids")),
                    evidence_ids=self._string_list(
                        (raw_set.get("metadata") or {}).get("evidence_ids")
                        if isinstance(raw_set.get("metadata"), dict)
                        else []
                    ),
                    chunk_ids=chunk_ids,
                    primary_chunk_ids=primary_chunk_ids,
                    supporting_chunk_ids=supporting_chunk_ids,
                    context_chunk_ids=context_chunk_ids,
                    structured_chunk_ids=structured_chunk_ids,
                    contradicting_chunk_ids=contradicting_chunk_ids,
                    citation_markers=[
                        str(item.get("marker"))
                        for item in raw_set.get("citation_markers") or []
                        if isinstance(item, dict) and item.get("marker")
                    ],
                    source_count=len(sources),
                    supporting_source_count=len(
                        {
                            ref.run_source_id or ref.url or ref.title or index
                            for index, ref in enumerate(sources)
                            if any(chunk in ref.chunk_ids for chunk in supporting_chunk_ids)
                        }
                    ),
                    contradicting_source_count=len(contradicting_chunk_ids),
                    insufficient_source_count=len(raw_set.get("missing_evidence") or []),
                    red_blue_flagged=bool(contradicting_chunk_ids),
                    sources=sources,
                    metadata={
                        "support_set_id": raw_set.get("support_set_id"),
                        "claim_type": raw_set.get("claim_type"),
                        "support_status": raw_set.get("support_status"),
                        "required_evidence_policy": raw_set.get(
                            "required_evidence_policy"
                        ),
                        "missing_evidence": raw_set.get("missing_evidence") or [],
                        "source": "claim_support_sets",
                    },
                )
            )
        return items

    def _get_claim_support_items(
        self,
        run_id: str,
        conn,
        run_sources: list[RunSourceItemView],
    ) -> list[ClaimEvidenceMapItemView]:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return []
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not (
                    _table_exists(evidence_conn, "claims")
                    and _table_exists(evidence_conn, "claim_support")
                    and _table_exists(evidence_conn, "evidence_chunks")
                ):
                    return []
                rows = evidence_conn.execute(
                    """
                    SELECT
                        c.claim_id,
                        c.claim_text,
                        c.risk_level,
                        c.required_evidence_count,
                        c.metadata_json AS claim_metadata_json,
                        cs.chunk_id,
                        cs.support_label,
                        cs.support_score,
                        cs.rationale,
                        cs.verified_at,
                        cs.binding_method,
                        cs.repair_round,
                        cs.pre_repair_label,
                        cs.post_repair_label,
                        cs.metadata_json AS support_metadata_json,
                        ec.document_id,
                        d.canonical_url,
                        d.original_url,
                        d.title,
                        d.domain,
                        d.source_family,
                        d.metadata_json AS document_metadata_json
                    FROM claims c
                    LEFT JOIN claim_support cs ON cs.claim_id = c.claim_id
                    LEFT JOIN evidence_chunks ec ON ec.chunk_id = cs.chunk_id
                    LEFT JOIN documents d ON d.document_id = ec.document_id
                    WHERE c.run_id = ?
                    ORDER BY c.claim_id, cs.support_score DESC, cs.chunk_id
                    """,
                    (run_id,),
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_claim_support", extra={"run_id": run_id})
            return []
        if not rows:
            return []
        source_index = self._run_source_index(run_sources)
        grouped: dict[str, dict] = {}
        for row in rows:
            claim_id = str(row["claim_id"])
            group = grouped.setdefault(
                claim_id,
                {
                    "claim_id": claim_id,
                    "claim_text": str(row["claim_text"] or ""),
                    "risk_level": row["risk_level"],
                    "required_evidence_count": row["required_evidence_count"],
                    "claim_metadata": self._json_load(row["claim_metadata_json"], {}),
                    "chunk_ids": [],
                    "sources": {},
                    "binding_methods": {},
                },
            )
            chunk_id = str(row["chunk_id"] or "")
            if chunk_id:
                group["chunk_ids"].append(chunk_id)
            document_id = str(row["document_id"] or "")
            url = row["canonical_url"] or row["original_url"]
            source = (
                source_index.get(document_id)
                or source_index.get(self._normalize_url(str(url or "")))
                or source_index.get(str(row["title"] or ""))
            )
            source_key = (
                source.run_source_id
                if source
                else self._normalize_url(str(url or "")) or document_id or chunk_id
            )
            if not source_key:
                continue
            ref = group["sources"].get(source_key)
            if ref is None:
                document_metadata = self._json_load(row["document_metadata_json"], {})
                origin = str(document_metadata.get("origin") or "external_web")
                ref = EvidenceMapSourceRefView(
                    run_source_id=source.run_source_id if source else None,
                    title=(source.title if source else None)
                    or row["title"]
                    or url
                    or document_id,
                    domain=(source.domain if source else None)
                    or row["domain"]
                    or self._domain_from_url(url),
                    url=(source.url if source else None) or url,
                    source_origin=(source.source_origin if source else origin),
                    source_family=(source.source_family if source else None)
                    or row["source_family"],
                    support_label=row["support_label"],
                    support_score=row["support_score"],
                    rationale=row["rationale"],
                    binding_method=row["binding_method"],
                    verified=bool(row["verified_at"]) if "verified_at" in row.keys() else True,
                )
                group["sources"][source_key] = ref
            binding_method = str(row["binding_method"] or "")
            if binding_method:
                group["binding_methods"][binding_method] = (
                    int(group["binding_methods"].get(binding_method, 0)) + 1
                )
            if chunk_id and chunk_id not in ref.chunk_ids:
                ref.chunk_ids.append(chunk_id)
            if chunk_id:
                ref.evidence_count += 1
        items: list[ClaimEvidenceMapItemView] = []
        for group in grouped.values():
            sources = list(group["sources"].values())
            supporting = sum(
                1
                for source in sources
                if str(source.support_label or "").lower()
                in {"support", "supports", "supported", "entails"}
            )
            contradicting = sum(
                1
                for source in sources
                if str(source.support_label or "").lower()
                in {"contradict", "contradicts", "refutes", "unsupported"}
            )
            insufficient = sum(
                1
                for source in sources
                if str(source.support_label or "").lower()
                in {"insufficient", "weak", "unclear", "not_enough_evidence"}
            )
            claim_metadata = group["claim_metadata"]
            items.append(
                ClaimEvidenceMapItemView(
                    claim_id=group["claim_id"],
                    claim_text=group["claim_text"],
                    risk_level=group["risk_level"],
                    coverage_ids=[
                        str(item) for item in claim_metadata.get("coverage_ids") or []
                    ],
                    chunk_ids=sorted(set(group["chunk_ids"])),
                    source_count=len(sources),
                    supporting_source_count=supporting,
                    contradicting_source_count=contradicting,
                    insufficient_source_count=insufficient,
                    red_blue_flagged=bool(
                        claim_metadata.get("red_blue_flagged")
                        or contradicting
                        or insufficient
                    ),
                    sources=sorted(
                        sources,
                        key=lambda ref: (
                            ref.support_label or "",
                            -(ref.support_score or 0),
                            ref.title or ref.url or "",
                        ),
                    ),
                    metadata={
                        "required_evidence_count": group[
                            "required_evidence_count"
                        ],
                        "binding_method_counts": group["binding_methods"],
                        "primary_binding_method": self._primary_count_key(
                            group["binding_methods"]
                        ),
                        **claim_metadata,
                    },
                )
            )
        return items

    @staticmethod
    def _primary_count_key(counts: dict[str, int]) -> str | None:
        if not counts:
            return None
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

    def _get_citation_evidence_items(
        self,
        run_id: str,
        conn,
        run_sources: list[RunSourceItemView],
    ) -> list[CitationEvidenceMapItemView]:
        payload = self._read_trace_payload(run_id, conn, "citation_render_trace.json")
        if not isinstance(payload, dict):
            return []
        references = payload.get("references")
        if not isinstance(references, list):
            return []
        source_index = self._run_source_index(run_sources)
        items: list[CitationEvidenceMapItemView] = []
        for index, reference in enumerate(references, start=1):
            if not isinstance(reference, dict):
                continue
            chunk_ids = [
                str(item)
                for item in (
                    reference.get("chunk_ids")
                    or reference.get("cited_chunk_ids")
                    or ([reference.get("chunk_id")] if reference.get("chunk_id") else [])
                )
                if str(item)
            ]
            document_ids = [
                str(item)
                for item in (
                    reference.get("document_ids")
                    or reference.get("cited_document_ids")
                    or (
                        [reference.get("document_id")]
                        if reference.get("document_id")
                        else []
                    )
                )
                if str(item)
            ]
            source_refs = self._source_refs_for_document_or_chunk_ids(
                run_id,
                conn,
                chunk_ids,
                document_ids,
                source_index,
            )
            items.append(
                CitationEvidenceMapItemView(
                    citation_key=str(
                        reference.get("citation_key")
                        or reference.get("marker")
                        or reference.get("number")
                        or f"citation:{index}"
                    ),
                    marker=(
                        str(reference.get("marker"))
                        if reference.get("marker") is not None
                        else None
                    ),
                    claim_ids=self._string_list(reference.get("claim_ids")),
                    support_set_ids=self._string_list(
                        reference.get("support_set_ids")
                    ),
                    chunk_ids=chunk_ids,
                    supporting_chunk_ids=self._string_list(
                        reference.get("supporting_chunk_ids")
                    ),
                    context_chunk_ids=self._string_list(
                        reference.get("context_chunk_ids")
                    ),
                    structured_chunk_ids=self._string_list(
                        reference.get("structured_chunk_ids")
                    ),
                    document_ids=document_ids,
                    source_count=len(source_refs),
                    sources=source_refs,
                    metadata={
                        key: value
                        for key, value in reference.items()
                        if key
                        not in {
                            "chunk_id",
                            "chunk_ids",
                            "cited_chunk_ids",
                            "supporting_chunk_ids",
                            "context_chunk_ids",
                            "structured_chunk_ids",
                            "document_id",
                            "document_ids",
                            "cited_document_ids",
                            "claim_ids",
                            "support_set_ids",
                        }
                    },
                )
            )
        return items

    def _get_document_sources(self, evidence_conn) -> list[RunSourceItemView]:
        if not _table_exists(evidence_conn, "documents"):
            return []
        rows = evidence_conn.execute(
            """
            SELECT d.*,
                   COALESCE(c.chunk_count, 0) AS chunk_count
            FROM documents d
            LEFT JOIN (
                SELECT document_id, COUNT(*) AS chunk_count
                FROM evidence_chunks
                GROUP BY document_id
            ) c ON c.document_id = d.document_id
            ORDER BY d.fetched_at DESC, d.document_id
            """
        ).fetchall()
        return [self._document_row_to_source(row) for row in rows]

    def _get_evidence_row_sources(self, evidence_conn) -> list[RunSourceItemView]:
        if not _table_exists(evidence_conn, "evidence"):
            return []
        rows = evidence_conn.execute(
            """
            SELECT
                COALESCE(NULLIF(source_url, ''), NULLIF(title, ''), 'unknown') AS source_key,
                MIN(id) AS first_evidence_id,
                MAX(title) AS title,
                MAX(source_url) AS source_url,
                MAX(search_provider) AS provider,
                MAX(SUBSTR(chunk_text, 1, 700)) AS text_preview,
                COUNT(*) AS evidence_count,
                SUM(CASE WHEN COALESCE(is_external_source, 1) THEN 1 ELSE 0 END) AS external_count,
                SUM(CASE WHEN COALESCE(selected_for_writer, 0) THEN 1 ELSE 0 END) AS selected_count,
                SUM(COALESCE(used_count, 0)) AS used_count,
                MAX(score) AS quality_score,
                GROUP_CONCAT(DISTINCT task_id) AS task_ids,
                GROUP_CONCAT(metadata, '\n') AS metadata_lines
            FROM evidence
            GROUP BY COALESCE(NULLIF(source_url, ''), NULLIF(title, ''), 'unknown')
            ORDER BY selected_count DESC, evidence_count DESC, title
            """
        ).fetchall()
        return [self._evidence_group_to_source(row) for row in rows]

    def _get_evidence_discovery_index(
        self,
        run_id: str,
        conn,
    ) -> dict[tuple[str, str, str], dict[str, object]]:
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return {}
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not _table_exists(evidence_conn, "evidence"):
                    return {}
                rows = evidence_conn.execute(
                    """
                    SELECT task_id, query, source_url, search_provider,
                           GROUP_CONCAT(metadata, '\n') AS metadata_lines
                    FROM evidence
                    GROUP BY task_id, query, source_url, search_provider
                    """
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_discovery_index", extra={"run_id": run_id})
            return {}
        index: dict[tuple[str, str, str], dict[str, object]] = {}
        for row in rows:
            metadata = self._merge_metadata_lines(row["metadata_lines"])
            index[
                (
                    str(row["task_id"] or ""),
                    str(row["query"] or ""),
                    str(row["source_url"] or ""),
                )
            ] = {
                "provider": row["search_provider"],
                "coverage_ids": metadata.get("coverage_ids") or [],
                "origin": metadata.get("origin"),
                "source_family": metadata.get("source_family"),
            }
        return index

    def _document_row_to_source(self, row) -> RunSourceItemView:
        metadata = self._json_load(row["metadata_json"], {})
        url = row["canonical_url"] or row["original_url"]
        origin = str(metadata.get("origin") or "").strip()
        if not origin:
            origin = "workspace" if metadata.get("workspace_source_id") else "external_web"
        return RunSourceItemView(
            run_source_id=f"doc:{row['document_id']}",
            document_id=row["document_id"],
            source_origin=origin,
            source_family=row["source_family"],
            url=url,
            canonical_url=row["canonical_url"],
            title=row["title"] or url or row["document_id"],
            domain=row["domain"] or self._domain_from_url(url),
            provider=str(metadata.get("provider") or metadata.get("search_provider") or ""),
            fetch_status="success",
            parse_status="success",
            chunk_count=int(row["chunk_count"] or 0),
            evidence_count=0,
            citation_count=0,
            task_ids=[],
            coverage_ids=[],
            quality_score=row["source_constraint_score"],
            credibility_score=row["credibility_score"],
            freshness_score=row["freshness_score"],
            citation_safe=bool(row["citation_safe"]),
            text_preview=None,
            metadata=metadata,
        )

    def _evidence_group_to_source(self, row) -> RunSourceItemView:
        metadata_list = [
            self._json_load(line, {})
            for line in str(row["metadata_lines"] or "").split("\n")
            if line.strip()
        ]
        coverage_ids: set[str] = set()
        source_family = None
        document_id = None
        workspace_source_id = None
        origin = None
        citation_safe = False
        for metadata in metadata_list:
            coverage_ids.update(str(item) for item in metadata.get("coverage_ids") or [])
            source_family = source_family or metadata.get("source_family")
            document_id = document_id or metadata.get("document_id")
            workspace_source_id = workspace_source_id or metadata.get("workspace_source_id")
            origin = origin or metadata.get("origin")
            citation_safe = citation_safe or bool(metadata.get("citation_safe"))
        url = row["source_url"]
        is_external = int(row["external_count"] or 0) > 0
        source_origin = str(origin or ("external_web" if is_external else "workspace"))
        if source_origin == "external_search":
            source_origin = "external_web"
        task_ids = [
            item for item in str(row["task_ids"] or "").split(",")
            if item and item != "None"
        ]
        evidence_count = int(row["evidence_count"] or 0)
        selected_count = int(row["selected_count"] or 0)
        used_count = int(row["used_count"] or 0)
        citation_count = used_count or selected_count
        metadata = {
            "workspace_source_id": workspace_source_id,
            "first_evidence_id": row["first_evidence_id"],
            "source_type": "snippet_evidence",
        }
        return RunSourceItemView(
            run_source_id=f"ev:{self._stable_hash(str(row['source_key']))}",
            document_id=str(document_id or "") or None,
            source_origin=source_origin,
            source_family=str(source_family or "") or None,
            url=url,
            canonical_url=url,
            title=row["title"] or url or "Untitled source",
            domain=self._domain_from_url(url),
            provider=row["provider"],
            fetch_status="not_recorded",
            parse_status="snippet",
            chunk_count=0,
            evidence_count=evidence_count,
            citation_count=citation_count,
            task_ids=sorted(set(task_ids)),
            coverage_ids=sorted(coverage_ids),
            quality_score=row["quality_score"],
            credibility_score=None,
            freshness_score=None,
            citation_safe=citation_safe,
            text_preview=row["text_preview"],
            metadata=metadata,
        )

    def _get_evidence_rows_by_ids(
        self,
        run_id: str,
        conn,
        evidence_ids: list[int],
    ) -> dict[int, sqlite3.Row]:
        if not evidence_ids:
            return {}
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return {}
        placeholders = ",".join("?" for _ in evidence_ids)
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not _table_exists(evidence_conn, "evidence"):
                    return {}
                rows = evidence_conn.execute(
                    f"SELECT * FROM evidence WHERE id IN ({placeholders})",
                    tuple(evidence_ids),
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_read_claim_evidence_rows", extra={"run_id": run_id})
            return {}
        return {int(row["id"]): row for row in rows}

    def _source_refs_for_evidence_rows(
        self,
        rows: list[sqlite3.Row],
        source_index: dict[str, RunSourceItemView],
    ) -> list[EvidenceMapSourceRefView]:
        by_key: dict[str, EvidenceMapSourceRefView] = {}
        for row in rows:
            source_key = self._evidence_row_source_key(row)
            if not source_key:
                continue
            source = source_index.get(source_key)
            row_metadata = self._json_load(row["metadata"], {})
            evidence_ref = f"E{row['id']}"
            chunk_id = str(row_metadata.get("chunk_id") or "")
            ref = by_key.get(source_key)
            if ref is None:
                ref = self._source_ref_from_source_or_row(source, row)
                by_key[source_key] = ref
            if evidence_ref not in ref.evidence_ids:
                ref.evidence_ids.append(evidence_ref)
                ref.evidence_count += 1
            if chunk_id and chunk_id not in ref.chunk_ids:
                ref.chunk_ids.append(chunk_id)
        return sorted(
            by_key.values(),
            key=lambda ref: (-ref.evidence_count, ref.title or ref.url or ""),
        )

    def _source_refs_for_document_or_chunk_ids(
        self,
        run_id: str,
        conn,
        chunk_ids: list[str],
        document_ids: list[str],
        source_index: dict[str, RunSourceItemView],
    ) -> list[EvidenceMapSourceRefView]:
        refs: list[EvidenceMapSourceRefView] = []
        matched_document_ids: set[str] = set()
        for source in source_index.values():
            if source.document_id and source.document_id in document_ids:
                ref = self._source_ref_from_source_or_row(source, None)
                for chunk_id in chunk_ids:
                    if chunk_id and chunk_id not in ref.chunk_ids:
                        ref.chunk_ids.append(chunk_id)
                refs.append(ref)
                matched_document_ids.add(source.document_id)
                continue
            source_chunk_id = source.metadata.get("chunk_id")
            if source_chunk_id and str(source_chunk_id) in chunk_ids:
                ref = self._source_ref_from_source_or_row(source, None)
                chunk_id = str(source_chunk_id)
                if chunk_id not in ref.chunk_ids:
                    ref.chunk_ids.append(chunk_id)
                refs.append(ref)
        missing_chunk_ids = [
            chunk_id
            for chunk_id in chunk_ids
            if not any(chunk_id in ref.chunk_ids for ref in refs)
        ]
        missing_document_ids = [
            document_id
            for document_id in document_ids
            if document_id not in matched_document_ids
        ]
        refs.extend(
            self._source_refs_from_chunk_documents(
                run_id,
                conn,
                missing_chunk_ids,
                missing_document_ids,
                source_index,
            )
        )
        return sorted(
            refs,
            key=lambda ref: (ref.title or ref.url or ref.run_source_id or ""),
        )

    def _source_refs_from_chunk_documents(
        self,
        run_id: str,
        conn,
        chunk_ids: list[str],
        document_ids: list[str],
        source_index: dict[str, RunSourceItemView],
    ) -> list[EvidenceMapSourceRefView]:
        if not chunk_ids and not document_ids:
            return []
        evidence_path = self._latest_evidence_store_path(run_id, conn)
        if evidence_path is None:
            return []
        filters = []
        params: list[str] = []
        if chunk_ids:
            filters.append(
                "ec.chunk_id IN (" + ",".join("?" for _ in chunk_ids) + ")"
            )
            params.extend(chunk_ids)
        if document_ids:
            filters.append(
                "d.document_id IN (" + ",".join("?" for _ in document_ids) + ")"
            )
            params.extend(document_ids)
        try:
            with sqlite3.connect(evidence_path) as evidence_conn:
                evidence_conn.row_factory = sqlite3.Row
                if not (
                    _table_exists(evidence_conn, "evidence_chunks")
                    and _table_exists(evidence_conn, "documents")
                ):
                    return []
                rows = evidence_conn.execute(
                    f"""
                    SELECT
                        ec.chunk_id,
                        d.document_id,
                        d.canonical_url,
                        d.original_url,
                        d.title,
                        d.domain,
                        d.source_family,
                        d.metadata_json
                    FROM documents d
                    LEFT JOIN evidence_chunks ec ON ec.document_id = d.document_id
                    WHERE {" OR ".join(filters)}
                    ORDER BY d.title, ec.chunk_id
                    """,
                    tuple(params),
                ).fetchall()
        except sqlite3.Error:
            logger.exception("failed_to_resolve_citation_sources", extra={"run_id": run_id})
            return []
        by_key: dict[str, EvidenceMapSourceRefView] = {}
        for row in rows:
            url = row["canonical_url"] or row["original_url"]
            document_id = str(row["document_id"] or "")
            source = (
                source_index.get(document_id)
                or source_index.get(self._normalize_url(str(url or "")))
                or source_index.get(str(row["title"] or ""))
            )
            key = source.run_source_id if source else document_id or str(url or "")
            if not key:
                continue
            ref = by_key.get(key)
            if ref is None:
                metadata = self._json_load(row["metadata_json"], {})
                origin = str(metadata.get("origin") or "external_web")
                ref = EvidenceMapSourceRefView(
                    run_source_id=source.run_source_id if source else None,
                    title=(source.title if source else None)
                    or row["title"]
                    or url
                    or document_id,
                    domain=(source.domain if source else None)
                    or row["domain"]
                    or self._domain_from_url(url),
                    url=(source.url if source else None) or url,
                    source_origin=(source.source_origin if source else origin),
                    source_family=(source.source_family if source else None)
                    or row["source_family"],
                )
                by_key[key] = ref
            chunk_id = str(row["chunk_id"] or "")
            if chunk_id and chunk_id not in ref.chunk_ids:
                ref.chunk_ids.append(chunk_id)
        return list(by_key.values())

    def _source_ref_from_source_or_row(
        self,
        source: RunSourceItemView | None,
        row,
    ) -> EvidenceMapSourceRefView:
        if source is not None:
            return EvidenceMapSourceRefView(
                run_source_id=source.run_source_id,
                title=source.title,
                domain=source.domain,
                url=source.url,
                source_origin=source.source_origin,
                source_family=source.source_family,
                evidence_count=0,
                citation_count=source.citation_count,
            )
        url = row["source_url"] if row is not None else None
        metadata = self._json_load(row["metadata"], {}) if row is not None else {}
        origin = str(metadata.get("origin") or "unknown")
        if origin == "external_search":
            origin = "external_web"
        return EvidenceMapSourceRefView(
            run_source_id=None,
            title=(row["title"] if row is not None else None) or url,
            domain=self._domain_from_url(url),
            url=url,
            source_origin=origin,
            source_family=metadata.get("source_family"),
            evidence_count=0,
            citation_count=0,
        )

    def _run_source_index(
        self,
        sources: list[RunSourceItemView],
    ) -> dict[str, RunSourceItemView]:
        index: dict[str, RunSourceItemView] = {}
        for source in sources:
            for key in {
                self._source_merge_key(source),
                self._normalize_url(source.canonical_url or ""),
                self._normalize_url(source.url or ""),
                source.document_id or "",
                source.title or "",
            }:
                if key:
                    index[key] = source
        return index

    def _evidence_row_source_key(self, row) -> str:
        url = self._normalize_url(str(row["source_url"] or ""))
        if url:
            return url
        title = str(row["title"] or "")
        return title or str(row["id"])

    def _latest_evidence_store_path(self, run_id: str, conn) -> Path | None:
        row = conn.execute(
            "SELECT evidence_store_path FROM research_attempts "
            "WHERE research_run_id = ? AND evidence_store_path IS NOT NULL "
            "ORDER BY attempt_number DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        if not row or not row[0]:
            return None
        path = Path(row[0])
        return path if path.exists() and path.is_file() else None

    def _read_trace_payload(self, run_id: str, conn, filename: str):
        row = conn.execute(
            "SELECT trace_dir FROM research_attempts "
            "WHERE research_run_id = ? AND trace_dir IS NOT NULL "
            "ORDER BY attempt_number DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        if not row or not row[0]:
            return None
        path = Path(row[0]) / filename
        if not path.exists() or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception(
                "failed_to_read_trace_payload",
                extra={"run_id": run_id, "filename": filename},
            )
            return None

    @staticmethod
    def _normalize_page(
        limit: int,
        offset: int,
        *,
        default: int = 50,
        maximum: int = 200,
    ) -> tuple[int, int]:
        try:
            normalized_limit = int(limit)
        except (TypeError, ValueError):
            normalized_limit = default
        try:
            normalized_offset = int(offset)
        except (TypeError, ValueError):
            normalized_offset = 0
        normalized_limit = max(1, min(maximum, normalized_limit))
        normalized_offset = max(0, normalized_offset)
        return normalized_limit, normalized_offset

    @staticmethod
    def _pagination(*, total: int, limit: int, offset: int) -> PaginationView:
        return PaginationView(
            total=max(0, total),
            limit=limit,
            offset=offset,
            has_more=offset + limit < total,
        )

    @staticmethod
    def _count_rows(conn, table: str, where: str, params: tuple[Any, ...]) -> int:
        if not _table_exists(conn, table):
            return 0
        row = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()
        return int(row[0] or 0) if row else 0

    def _latest_attempt_evidence_counts(self, run_id: str, conn) -> tuple[int, int]:
        path = self._latest_evidence_store_path(run_id, conn)
        if path is None:
            return 0, 0
        try:
            with sqlite3.connect(path) as evidence_conn:
                documents = (
                    self._count_rows(evidence_conn, "documents", "1 = 1", ())
                    if _table_exists(evidence_conn, "documents")
                    else 0
                )
                chunks = (
                    self._count_rows(evidence_conn, "evidence_chunks", "1 = 1", ())
                    if _table_exists(evidence_conn, "evidence_chunks")
                    else 0
                )
        except sqlite3.Error:
            logger.exception("failed_to_count_attempt_evidence", extra={"run_id": run_id})
            return 0, 0
        return documents, chunks

    def _claim_count_from_traces(self, run_id: str, conn) -> int:
        outline = self._read_trace_payload(run_id, conn, "claim_evidence_outline.json")
        if isinstance(outline, dict):
            summary = outline.get("summary")
            if isinstance(summary, dict):
                return int(summary.get("keep_claim_count") or 0) + int(
                    summary.get("repair_claim_count") or 0
                )
            claims = outline.get("claims")
            if isinstance(claims, list):
                return len(claims)
        return 0

    def _citation_count_from_traces(self, run_id: str, conn) -> int:
        trace = self._read_trace_payload(run_id, conn, "citation_render_trace.json")
        if isinstance(trace, dict):
            summary = trace.get("summary")
            if isinstance(summary, dict):
                for key in (
                    "valid_citation_marker_count",
                    "citation_marker_count",
                    "citation_count",
                ):
                    if key in summary:
                        return int(summary.get(key) or 0)
            for key in ("valid_citation_marker_count", "citation_marker_count"):
                if key in trace:
                    return int(trace.get(key) or 0)
        return 0

    def _cheap_run_source_count(self, run_id: str, conn) -> int:
        if _table_exists(conn, "run_sources"):
            return self._count_rows(conn, "run_sources", "research_run_id = ?", (run_id,))
        if _table_exists(conn, "source_lifecycle_events"):
            row = conn.execute(
                "SELECT COUNT(DISTINCT COALESCE(run_source_id, document_id, url, candidate_source_id)) "
                "FROM source_lifecycle_events WHERE research_run_id = ?",
                (run_id,),
            ).fetchone()
            return int(row[0] or 0) if row else 0
        return 0

    def _latest_final_report_artifact_id(self, run_id: str) -> str | None:
        with get_connection(self._db_path) as conn:
            if not _table_exists(conn, "research_run_artifacts"):
                return None
            row = conn.execute(
                "SELECT artifact_id FROM research_run_artifacts "
                "WHERE research_run_id = ? AND artifact_type = 'final_report' "
                "ORDER BY created_at DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            return str(row[0]) if row and row[0] else None

    def _audit_artifact_index(self, run_id: str, conn) -> list[str]:
        row = conn.execute(
            "SELECT trace_dir, artifact_dir FROM research_attempts "
            "WHERE research_run_id = ? ORDER BY attempt_number DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        trace_dir = Path(row[0]) if row and row[0] else None
        artifact_dir = Path(row[1]) if row and row[1] else None
        present: list[str] = []
        for key, filename in AUDIT_ARTIFACT_FILES.items():
            candidates = []
            if trace_dir is not None:
                candidates.append(trace_dir / filename)
            if artifact_dir is not None:
                candidates.append(artifact_dir / filename)
            if any(path.exists() and path.is_file() for path in candidates):
                present.append(key)
        return present

    @staticmethod
    def _slim_run_source(source: RunSourceItemView) -> RunSourceItemView:
        preview = source.text_preview
        if preview and len(preview) > 700:
            preview = preview[:700] + "..."
        return source.model_copy(
            update={
                "text_preview": preview,
                "metadata": {},
                "verified_claim_ids": source.verified_claim_ids[:20],
                "verified_chunk_ids": source.verified_chunk_ids[:20],
            }
        )

    @staticmethod
    def _slim_discovery_source(
        source: DiscoverySourceItemView,
    ) -> DiscoverySourceItemView:
        return source.model_copy(update={"metadata": {}})

    @staticmethod
    def _summarize_sources(sources: list[RunSourceItemView]) -> RunSourceSummary:
        return RunSourceSummary(
            total=len(sources),
            external=sum(1 for source in sources if source.source_origin in {"external_web", "active_search", "iterative_retrieval"}),
            workspace=sum(1 for source in sources if source.source_origin == "workspace"),
            cited=sum(1 for source in sources if source.citation_count > 0),
            fulltext=sum(1 for source in sources if source.chunk_count > 0),
            snippet=sum(1 for source in sources if source.chunk_count == 0 and source.evidence_count > 0),
            verified=sum(1 for source in sources if source.verified),
        )

    @staticmethod
    def _summarize_discovery(
        items: list[DiscoverySourceItemView],
    ) -> DiscoverySourceSummary:
        return DiscoverySourceSummary(
            total=len(items),
            accepted=sum(1 for item in items if item.decision == "accepted"),
            rejected=sum(1 for item in items if item.decision == "rejected"),
            duplicate=sum(1 for item in items if item.decision == "duplicate"),
            fetch_failed=sum(1 for item in items if item.decision == "fetch_failed"),
            external=sum(1 for item in items if item.source_origin in {"external_web", "active_search", "iterative_retrieval"}),
            workspace=sum(1 for item in items if item.source_origin == "workspace"),
        )

    @staticmethod
    def _source_merge_key(source: RunSourceItemView) -> str:
        return source.canonical_url or source.url or source.document_id or source.run_source_id

    @staticmethod
    def _normalize_url(value: str) -> str:
        return value.strip().rstrip("/")

    @staticmethod
    def _parse_evidence_ref(value) -> int | None:
        if isinstance(value, int):
            return value
        text = str(value or "").strip()
        if not text:
            return None
        if text.startswith("E") and text[1:].isdigit():
            return int(text[1:])
        if text.isdigit():
            return int(text)
        return None

    @staticmethod
    def _optional_bool(value) -> bool | None:
        if value is None:
            return None
        return bool(value)

    @staticmethod
    def _stable_hash(value: str) -> str:
        return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _domain_from_url(url: str | None) -> str | None:
        if not url:
            return None
        try:
            return urlsplit(url).netloc.removeprefix("www.") or None
        except ValueError:
            return None

    @staticmethod
    def _json_load(value: str | None, default):
        if not value:
            return default
        try:
            parsed = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return default
        return parsed if isinstance(parsed, type(default)) else default

    @staticmethod
    def _string_list(value) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, list | tuple | set):
            return [str(item) for item in value if str(item)]
        return [str(value)] if str(value) else []

    @staticmethod
    def _json_dump(value) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(UTC).isoformat()

    def _get_source_lifecycle_timeline(
        self,
        workspace_id: str,
        run_id: str,
        conn,
    ) -> list[SourceLifecycleTimelineItemView]:
        if not _table_exists(conn, "source_lifecycle_events"):
            return []
        rows = conn.execute(
            """SELECT *
               FROM source_lifecycle_events
               WHERE workspace_id = ? AND research_run_id = ?
               ORDER BY
                 CASE
                   WHEN payload_json LIKE '%"sync_source": "live_execution"%'
                   THEN 0
                   ELSE 1
                 END ASC,
                 created_at DESC,
                 event_stage ASC,
                 event_type ASC
               LIMIT 300""",
            (workspace_id, run_id),
        ).fetchall()
        items: list[SourceLifecycleTimelineItemView] = []
        for row in rows:
            payload = self._json_load(row["payload_json"], {})
            items.append(
                SourceLifecycleTimelineItemView(
                    event_id=str(row["event_id"]),
                    event_stage=str(row["event_stage"]),
                    event_type=str(row["event_type"]),
                    event_status=str(row["event_status"]),
                    candidate_source_id=(
                        str(row["candidate_source_id"])
                        if row["candidate_source_id"]
                        else None
                    ),
                    run_source_id=(
                        str(row["run_source_id"]) if row["run_source_id"] else None
                    ),
                    source_origin=(
                        str(row["source_origin"]) if row["source_origin"] else None
                    ),
                    source_family=(
                        str(row["source_family"]) if row["source_family"] else None
                    ),
                    provider=str(row["provider"]) if row["provider"] else None,
                    query=str(row["query"]) if row["query"] else None,
                    url=str(row["url"]) if row["url"] else None,
                    domain=str(row["domain"]) if row["domain"] else None,
                    title=str(row["title"]) if row["title"] else None,
                    document_id=(
                        str(row["document_id"]) if row["document_id"] else None
                    ),
                    chunk_id=str(row["chunk_id"]) if row["chunk_id"] else None,
                    claim_id=str(row["claim_id"]) if row["claim_id"] else None,
                    citation_key=(
                        str(row["citation_key"]) if row["citation_key"] else None
                    ),
                    task_id=str(row["task_id"]) if row["task_id"] else None,
                    coverage_ids=[
                        str(item)
                        for item in self._json_load(row["coverage_ids_json"], [])
                    ],
                    reason_code=(
                        str(row["reason_code"]) if row["reason_code"] else None
                    ),
                    message=str(row["message"]) if row["message"] else None,
                    sync_source=(
                        str(payload.get("sync_source"))
                        if payload.get("sync_source")
                        else None
                    ),
                    created_at=datetime.fromisoformat(row["created_at"]),
                    metadata=payload,
                )
            )
        return items

    def _merge_metadata_lines(self, value: str | None) -> dict[str, object]:
        merged: dict[str, object] = {}
        coverage_ids: set[str] = set()
        for line in str(value or "").split("\n"):
            metadata = self._json_load(line, {})
            if not isinstance(metadata, dict):
                continue
            for coverage_id in metadata.get("coverage_ids") or []:
                coverage_ids.add(str(coverage_id))
            for key in ("origin", "source_family", "workspace_source_id", "document_id"):
                if key not in merged and metadata.get(key):
                    merged[key] = metadata.get(key)
        if coverage_ids:
            merged["coverage_ids"] = sorted(coverage_ids)
        return merged

    def _get_events(self, run_id: str, conn) -> list[ResearchRunEventView]:
        rows = conn.execute(
            "SELECT event_id, event_type, sequence_number, payload_json, created_at "
            "FROM research_run_events WHERE research_run_id = ? "
            "ORDER BY sequence_number LIMIT 200",
            (run_id,),
        ).fetchall()
        return [
            ResearchRunEventView(
                event_id=r[0],
                event_type=r[1],
                sequence=r[2],
                payload_json=r[3],
                created_at=r[4],
            )
            for r in rows
        ]

    def _get_artifacts(self, run_id: str, conn) -> list[ArtifactSummary]:
        rows = conn.execute(
            "SELECT artifact_id, artifact_type, created_at "
            "FROM research_run_artifacts WHERE research_run_id = ? "
            "ORDER BY created_at DESC",
            (run_id,),
        ).fetchall()
        return [
            ArtifactSummary(artifact_id=r[0], artifact_type=r[1], created_at=r[2])
            for r in rows
        ]

    def _get_audit_artifacts(
        self,
        workspace_id: str,
        run_id: str,
        conn,
    ) -> dict[str, AuditArtifactView]:
        row = conn.execute(
            "SELECT trace_dir, artifact_dir FROM research_attempts "
            "WHERE research_run_id = ? ORDER BY attempt_number DESC LIMIT 1",
            (run_id,),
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
            result[key] = self._read_audit_artifact(filename, candidates)
            if result[key].status == "present":
                result[
                    key
                ].raw_url = (
                    f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}"
                    f"/audit-artifacts/{key}"
                )
        return result

    @staticmethod
    def _read_audit_artifact(
        name: str,
        candidates: list[Path],
    ) -> AuditArtifactView:
        for path in candidates:
            if not path.exists() or not path.is_file():
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                payload = {}
            return AuditArtifactView(
                name=name,
                status="present",
                summary=ResearchRunViewService._summarize_audit_payload(payload),
                raw_path=str(path),
                message="",
            )
        return AuditArtifactView(name=name, status="not_available")

    @staticmethod
    def _summarize_audit_payload(payload) -> dict:
        if isinstance(payload, list):
            return {"item_count": len(payload)}
        if not isinstance(payload, dict):
            return {"type": type(payload).__name__}
        summary = payload.get("summary")
        if isinstance(summary, dict):
            merged = dict(summary)
            for key in ("status", "red_blue_mode", "pipeline_version"):
                if key in payload and key not in merged:
                    merged[key] = payload.get(key)
            claim_binding_summary = payload.get("claim_binding_summary")
            if isinstance(claim_binding_summary, dict):
                for key in (
                    "bound",
                    "no_support",
                    "retrieval_error",
                    "marker_invalid",
                    "citation_marker",
                ):
                    if key in claim_binding_summary and key not in merged:
                        merged[key] = claim_binding_summary.get(key)
            return merged
        if "error_code" in payload or "error_message" in payload:
            return {
                "error_code": payload.get("error_code"),
                "error_message": payload.get("error_message"),
                "failure_phase": payload.get("failure_phase"),
            }
        if "schema_version" in payload and "artifacts" in payload:
            artifacts = payload.get("artifacts")
            traces = payload.get("trace_artifacts")
            return {
                "schema_version": payload.get("schema_version"),
                "artifact_count": len(artifacts) if isinstance(artifacts, list) else 0,
                "trace_artifact_count": len(traces) if isinstance(traces, list) else 0,
            }
        if "schema_version" in payload and "config_snapshot" in payload:
            artifacts = payload.get("artifacts")
            config_snapshot = payload.get("config_snapshot")
            return {
                "schema_version": payload.get("schema_version"),
                "artifact_count": len(artifacts) if isinstance(artifacts, list) else 0,
                "rag_profile": (config_snapshot or {}).get("rag_profile")
                if isinstance(config_snapshot, dict)
                else None,
                "red_blue_mode": (config_snapshot or {}).get("red_blue_mode")
                if isinstance(config_snapshot, dict)
                else None,
            }
        budgets = None
        if "budgets" in payload and isinstance(payload["budgets"], dict):
            budgets = payload["budgets"]
        elif (
            "budget_policy" in payload
            and isinstance(payload["budget_policy"], dict)
        ):
            budgets = payload["budget_policy"]
        if isinstance(budgets, dict):
            return {
                "schema_version": payload.get("schema_version"),
                "budget_count": len(budgets),
                "max_total_tasks": budgets.get("max_total_tasks"),
                "max_dag_tasks": budgets.get("max_dag_tasks"),
                "max_dag_concurrency": budgets.get("max_dag_concurrency"),
                "max_dynamic_revisions": budgets.get("max_dynamic_revisions"),
                "max_total_dynamic_tasks": budgets.get("max_total_dynamic_tasks"),
                "red_blue_max_claims": budgets.get("red_blue_max_claims"),
                "max_total_active_search": budgets.get("max_total_active_search"),
                "max_iterative_retrieval_rounds": budgets.get(
                    "max_iterative_retrieval_rounds"
                ),
            }
        if (
            "invalid_citation_marker_count" in payload
            or "valid_citation_marker_count" in payload
            or "citation_marker_count" in payload
        ):
            return {
                "citation_marker_count": payload.get(
                    "citation_marker_count",
                    payload.get("marker_count"),
                ),
                "valid_citation_marker_count": payload.get(
                    "valid_citation_marker_count",
                    payload.get("valid_marker_count"),
                ),
                "invalid_citation_marker_count": payload.get(
                    "invalid_citation_marker_count"
                ),
                "citation_validity_rate": payload.get("citation_validity_rate"),
            }
        if "calls" in payload and isinstance(payload["calls"], list):
            return {"call_count": len(payload["calls"])}
        if "broker_traces" in payload and isinstance(payload["broker_traces"], list):
            return {
                "route_count": len(payload.get("routes") or []),
                "broker_trace_count": len(payload["broker_traces"]),
                "fallback_count": len(payload.get("fallbacks") or []),
            }
        if "routes" in payload and isinstance(payload["routes"], list):
            return {"route_count": len(payload["routes"])}
        if "providers" in payload and isinstance(payload["providers"], list):
            return {"provider_count": len(payload["providers"])}
        if "errors" in payload and isinstance(payload["errors"], list):
            return {"error_count": len(payload["errors"])}
        if "fallbacks" in payload and isinstance(payload["fallbacks"], list):
            return {"fallback_count": len(payload["fallbacks"])}
        if "items" in payload and isinstance(payload["items"], list):
            return {"item_count": len(payload["items"])}
        if "claims" in payload and isinstance(payload["claims"], list):
            return {"claim_count": len(payload["claims"])}
        if "claim_bindings" in payload and isinstance(payload["claim_bindings"], list):
            return {"binding_count": len(payload["claim_bindings"])}
        if "coverage_items" in payload and isinstance(payload["coverage_items"], list):
            return {"coverage_item_count": len(payload["coverage_items"])}
        if "sections" in payload and isinstance(payload["sections"], list):
            return {"section_count": len(payload["sections"])}
        if "argument_slots" in payload and isinstance(payload["argument_slots"], list):
            return {"argument_slot_count": len(payload["argument_slots"])}
        if "status" in payload:
            return {"status": payload.get("status")}
        return {
            key: payload.get(key)
            for key in (
                "schema_version",
                "depth",
                "review_mode",
                "source_scope",
                "red_blue_mode",
            )
            if key in payload
        }

    def _get_children(self, run_id: str, conn) -> list[ChildRunSummary]:
        rows = conn.execute(
            "SELECT child_run_id, relation_type, created_at "
            "FROM research_run_relations WHERE parent_run_id = ? "
            "ORDER BY created_at DESC",
            (run_id,),
        ).fetchall()
        return [
            ChildRunSummary(child_run_id=r[0], relation_type=r[1], created_at=r[2])
            for r in rows
        ]

    def _get_repair_merge_summaries(
        self,
        workspace_id: str,
        run_id: str,
        conn,
    ) -> list[RepairMergeSummaryView]:
        if not _table_exists(conn, "repair_merge_summaries"):
            return []
        rows = conn.execute(
            """SELECT *
               FROM repair_merge_summaries
               WHERE workspace_id = ? AND parent_run_id = ?
               ORDER BY updated_at DESC""",
            (workspace_id, run_id),
        ).fetchall()
        return [
            RepairMergeSummaryView(
                repair_summary_id=str(row["repair_summary_id"]),
                root_run_id=str(row["root_run_id"]),
                parent_run_id=str(row["parent_run_id"]),
                child_run_id=str(row["child_run_id"]),
                relation_type=str(row["relation_type"]),
                target_coverage_ids=[
                    str(item)
                    for item in self._json_load(
                        row["target_coverage_ids_json"],
                        [],
                    )
                ],
                source_task_ids=[
                    str(item)
                    for item in self._json_load(row["source_task_ids_json"], [])
                ],
                repair_reason=(
                    str(row["repair_reason"]) if row["repair_reason"] else None
                ),
                child_status=str(row["child_status"]),
                source_delta=self._json_load(row["source_delta_json"], {}),
                evidence_delta=self._json_load(row["evidence_delta_json"], {}),
                coverage_delta=self._json_load(row["coverage_delta_json"], {}),
                claim_delta=self._json_load(row["claim_delta_json"], {}),
                citation_delta=self._json_load(row["citation_delta_json"], {}),
                report_staleness_status=str(row["report_staleness_status"]),
                verifier_rerun_recommended=bool(row["verifier_rerun_recommended"]),
                warnings=[
                    str(item)
                    for item in self._json_load(row["warnings_json"], [])
                ],
                updated_at=(
                    datetime.fromisoformat(row["updated_at"])
                    if row["updated_at"]
                    else None
                ),
            )
            for row in rows
        ]

    def _get_artifact_contract(
        self,
        workspace_id: str,
        run_id: str,
        conn,
    ) -> ArtifactContractView | None:
        if not _table_exists(conn, "research_artifact_contracts"):
            return None
        row = conn.execute(
            """SELECT * FROM research_artifact_contracts
               WHERE workspace_id = ? AND research_run_id = ?
               ORDER BY updated_at DESC LIMIT 1""",
            (workspace_id, run_id),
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

    def _get_report_versions(self, run_id: str, conn) -> list[ReportVersionSummary]:
        if _table_exists(conn, "research_sessions"):
            session_select = "rs.research_session_id, rs.question, "
            session_join = (
                "LEFT JOIN research_sessions rs ON rs.report_version_id = rv.report_version_id "
            )
        else:
            session_select = "NULL AS research_session_id, NULL AS question, "
            session_join = ""
        rows = conn.execute(
            "SELECT rv.report_version_id, rv.version_number, rv.status, "
            f"rv.source_set_checksum, {session_select}"
            "rv.created_at, rv.completed_at "
            "FROM report_versions rv "
            "JOIN report_version_sources rvs ON rvs.report_version_id = rv.report_version_id "
            f"{session_join}"
            "WHERE rvs.research_run_id = ? "
            "ORDER BY rv.version_number DESC",
            (run_id,),
        ).fetchall()
        return [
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

    @staticmethod
    def _compute_totals(workspace_id: str, conn) -> ResearchRunTotalsView:
        row = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='running' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) "
            "FROM research_runs WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        return ResearchRunTotalsView(
            total_runs=int(row[0] or 0) if row else 0,
            queued_runs=int(row[1] or 0) if row else 0,
            running_runs=int(row[2] or 0) if row else 0,
            completed_runs=int(row[3] or 0) if row else 0,
            failed_runs=int(row[4] or 0) if row else 0,
        )

    @staticmethod
    def _get_snapshot_summary(workspace_id: str, conn) -> dict | None:
        row = conn.execute(
            "SELECT snapshot_id FROM research_input_snapshots WHERE workspace_id = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (workspace_id,),
        ).fetchone()
        if not row:
            return None
        return {"snapshot_id": str(row[0]), "can_start_research_run": True}
