"""Source view service — aggregate Source Library for frontend."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.ui_read_models.domain.errors import (
    cross_workspace_rejected,
)
from open_deep_research_app.ui_read_models.domain.models import (
    ChunkPreviewItem,
    EvidencePreviewItem,
    IngestionEventSummaryView,
    IngestionJobSummaryView,
    SourceDetailView,
    SourceHistoricalRunView,
    SourceLibraryTotals,
    SourceLibraryView,
    SourceLifecycleSummaryView,
    SourceListItemView,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _parse_json(value: Any, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    if not value:
        return fallback or {}
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError:
        return fallback or {}
    return parsed if isinstance(parsed, dict) else fallback or {}


def _parse_json_array(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if item is not None]


def _row_dict(row: Any) -> dict[str, Any]:
    return dict(row)


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _humanize_event_type(event_type: str) -> str:
    return event_type.replace("_", " ").capitalize()


def _event_status(event_type: str) -> str:
    if event_type == "job_failed":
        return "failed"
    if event_type in {
        "asset_created",
        "document_created",
        "chunks_created",
        "index_completed",
        "job_completed",
    }:
        return "completed"
    if event_type == "job_started":
        return "running"
    return "running"


def _event_severity(event_type: str) -> str:
    return "error" if event_type == "job_failed" else "info"


def _event_message(event_type: str, payload: dict[str, Any]) -> str:
    if event_type == "job_started":
        return "Ingestion started"
    if event_type == "asset_created":
        return "Source asset created"
    if event_type == "document_created":
        return "Document indexed"
    if event_type == "chunks_created":
        chunk_count = payload.get("chunk_count")
        if chunk_count is not None:
            return f"Created {chunk_count} chunks"
        return "Chunks created"
    if event_type == "index_completed":
        return "Index completed"
    if event_type == "job_completed":
        chunk_count = payload.get("chunk_count")
        if chunk_count is not None:
            return f"Ingestion completed with {chunk_count} chunks"
        return "Ingestion completed"
    if event_type == "job_failed":
        error = payload.get("error")
        if error:
            return f"Ingestion failed: {error}"
        return "Ingestion failed"
    return _humanize_event_type(event_type)


def _event_stage(event_type: str, payload: dict[str, Any]) -> str | None:
    stage = payload.get("stage") or payload.get("current_stage")
    if stage:
        return str(stage)
    if event_type == "job_started":
        return "queued"
    if event_type == "chunks_created":
        return "chunking"
    if event_type == "document_created":
        return "indexing"
    if event_type in {"job_completed", "job_failed"}:
        return _event_status(event_type)
    return None


_INGESTION_EVENT_ORDER_SQL = """
CASE ie.event_type
  WHEN 'job_started' THEN 10
  WHEN 'stage_changed' THEN 20
  WHEN 'progress_updated' THEN 30
  WHEN 'asset_created' THEN 40
  WHEN 'document_created' THEN 50
  WHEN 'chunks_created' THEN 60
  WHEN 'index_completed' THEN 70
  WHEN 'job_completed' THEN 90
  WHEN 'job_failed' THEN 95
  ELSE 80
END
"""


class SourceViewService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def _check_workspace(self, workspace_id: str, conn) -> None:
        row = conn.execute(
            "SELECT status FROM workspaces WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        if row is None:
            return
        if row[0] in ("deleted", "archived"):
            raise cross_workspace_rejected()

    def build_source_library(self, workspace_id: str) -> SourceLibraryView:
        with get_connection(self._db_path) as conn:
            self._check_workspace(workspace_id, conn)
            sources = self._list_sources(workspace_id, conn)
            jobs = self._list_active_jobs(workspace_id, conn)
            recent_events = self._list_recent_events(workspace_id, conn)
            totals = self._compute_totals(sources, jobs)
        return SourceLibraryView(
            workspace_id=workspace_id,
            sources=sources,
            active_jobs=jobs,
            recent_events=recent_events,
            totals=totals,
        )

    def build_source_detail(
        self, workspace_id: str, workspace_source_id: str
    ) -> SourceDetailView:
        with get_connection(self._db_path) as conn:
            self._check_workspace(workspace_id, conn)

            srow = conn.execute(
                "SELECT * FROM workspace_sources "
                "WHERE workspace_source_id = ? AND workspace_id = ?",
                (workspace_source_id, workspace_id),
            ).fetchone()
            if srow is None:
                srow = conn.execute(
                    "SELECT * FROM workspace_sources WHERE workspace_source_id = ?",
                    (workspace_source_id,),
                ).fetchone()
                if srow is None:
                    from open_deep_research_app.core.errors import AppError
                    from open_deep_research_app.ui_read_models.domain.errors import (
                        UI_SOURCE_NOT_FOUND,
                    )
                    raise AppError(code=UI_SOURCE_NOT_FOUND, message="Source not found.", status_code=404)
                ws = srow[1] if len(srow) > 1 else ""
                if ws != workspace_id:
                    raise cross_workspace_rejected()

            source = self._row_to_list_item(srow)
            promotion = self._latest_promotion_for_source(workspace_source_id, conn)
            if promotion is not None:
                source = self._with_promotion_lineage(source, promotion)
            lifecycle_summary, historical_runs = self._source_lifecycle_history(
                workspace_id=workspace_id,
                workspace_source_id=workspace_source_id,
                source=source,
                conn=conn,
            )

            jrows = conn.execute(
                "SELECT * FROM ingestion_jobs WHERE workspace_source_id = ? "
                "ORDER BY created_at DESC LIMIT 10",
                (workspace_source_id,),
            ).fetchall()
            jobs = [self._row_to_job_summary(j) for j in jrows]

            events = self._list_source_events(workspace_source_id, conn)
            jobs = [
                job.model_copy(
                    update={
                        "latest_event": next(
                            (
                                event
                                for event in reversed(events)
                                if event.job_id == job.job_id
                            ),
                            None,
                        )
                    }
                )
                for job in jobs
            ]
            chunks = self._get_chunk_preview(
                workspace_id=workspace_id,
                document_id=str(srow["document_id"]) if srow["document_id"] else None,
            )
            evidence_preview = self._get_evidence_preview(
                workspace_id=workspace_id,
                document_id=str(srow["document_id"]) if srow["document_id"] else None,
            )

        return SourceDetailView(
            source=source,
            ingestion_jobs=jobs,
            ingestion_events=events,
            chunk_preview=chunks,
            evidence_preview=evidence_preview,
            lifecycle_summary=lifecycle_summary,
            historical_runs=historical_runs,
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _list_sources(self, workspace_id: str, conn) -> list[SourceListItemView]:
        rows = conn.execute(
            "SELECT ws.*, "
            "(SELECT ingestion_job_id FROM ingestion_jobs ij "
            " WHERE ij.workspace_source_id = ws.workspace_source_id "
            " ORDER BY ij.created_at DESC LIMIT 1) AS last_job_id "
            "FROM workspace_sources ws WHERE ws.workspace_id = ? "
            "AND ws.business_status != 'deleted' "
            "ORDER BY ws.created_at DESC LIMIT 200",
            (workspace_id,),
        ).fetchall()
        return [self._row_to_list_item(r) for r in rows]

    def _latest_promotion_for_source(
        self,
        workspace_source_id: str,
        conn,
    ) -> dict[str, Any] | None:
        if not _table_exists(conn, "workspace_source_promotions"):
            return None
        row = conn.execute(
            """
            SELECT *
            FROM workspace_source_promotions
            WHERE workspace_source_id = ?
            ORDER BY updated_at DESC, created_at DESC
            LIMIT 1
            """,
            (workspace_source_id,),
        ).fetchone()
        return _row_dict(row) if row else None

    def _with_promotion_lineage(
        self,
        source: SourceListItemView,
        promotion: dict[str, Any],
    ) -> SourceListItemView:
        metadata = dict(source.metadata)
        source_locator = dict(metadata.get("source_locator") or {})
        promotion_metadata = _parse_json(promotion.get("metadata_json"))
        promotion_metadata.update(
            {
                "workspace_source_promotion_id": promotion.get(
                    "workspace_source_promotion_id"
                ),
                "promoted_from_run_id": promotion.get("research_run_id"),
                "promoted_from_run_source_id": promotion.get("run_source_id"),
                "promoted_from_document_id": promotion.get(
                    "promoted_from_document_id"
                ),
                "source_origin": promotion.get("source_origin"),
                "source_family": promotion.get("source_family"),
                "coverage_ids": _parse_json_array(
                    promotion.get("coverage_ids_json")
                ),
                "task_ids": _parse_json_array(promotion.get("task_ids_json")),
                "citation_count": int(promotion.get("citation_count") or 0),
                "evidence_count": int(promotion.get("evidence_count") or 0),
                "promotion_mode": promotion.get("promotion_mode"),
                "promotion_status": promotion.get("promotion_status"),
                "reason": promotion.get("reason"),
                "source_url": promotion.get("source_url"),
                "canonical_url": promotion.get("canonical_url"),
            }
        )
        source_locator["promotion_metadata"] = promotion_metadata
        metadata["source_locator"] = source_locator
        return source.model_copy(update={"metadata": metadata})

    def _source_lifecycle_history(
        self,
        *,
        workspace_id: str,
        workspace_source_id: str,
        source: SourceListItemView,
        conn,
    ) -> tuple[SourceLifecycleSummaryView, list[SourceHistoricalRunView]]:
        promotions = self._promotions_for_source(workspace_source_id, conn)
        dedupe_keys = self._source_dedupe_keys(source, promotions)
        reused = self._run_source_reuse_rows(workspace_id, dedupe_keys, conn)
        historical_runs = self._merge_source_history(promotions, reused)
        summary = self._build_lifecycle_summary(dedupe_keys, historical_runs)
        return summary, historical_runs

    def _promotions_for_source(
        self,
        workspace_source_id: str,
        conn,
    ) -> list[dict[str, Any]]:
        if not _table_exists(conn, "workspace_source_promotions"):
            return []
        rows = conn.execute(
            """
            SELECT *
            FROM workspace_source_promotions
            WHERE workspace_source_id = ?
            ORDER BY updated_at DESC, created_at DESC
            """,
            (workspace_source_id,),
        ).fetchall()
        return [_row_dict(row) for row in rows]

    @staticmethod
    def _normalize_url(value: Any) -> str:
        return str(value or "").strip().rstrip("/")

    def _source_dedupe_keys(
        self,
        source: SourceListItemView,
        promotions: list[dict[str, Any]],
    ) -> list[str]:
        metadata = source.metadata or {}
        locator = _parse_json(metadata.get("source_locator"))
        keys = {
            self._normalize_url(locator.get("canonical_url")),
            self._normalize_url(locator.get("url")),
        }
        for promotion in promotions:
            keys.add(self._normalize_url(promotion.get("canonical_url")))
            keys.add(self._normalize_url(promotion.get("source_url")))
        return sorted(key for key in keys if key)

    def _run_source_reuse_rows(
        self,
        workspace_id: str,
        dedupe_keys: list[str],
        conn,
    ) -> list[dict[str, Any]]:
        if not dedupe_keys or not _table_exists(conn, "research_run_sources"):
            return []
        placeholders = ",".join("?" for _ in dedupe_keys)
        rows = conn.execute(
            f"""
            SELECT *
            FROM research_run_sources
            WHERE workspace_id = ?
              AND (
                rtrim(coalesce(canonical_url, ''), '/') IN ({placeholders})
                OR rtrim(coalesce(url, ''), '/') IN ({placeholders})
              )
            ORDER BY updated_at DESC, created_at DESC
            LIMIT 200
            """,
            (workspace_id, *dedupe_keys, *dedupe_keys),
        ).fetchall()
        return [_row_dict(row) for row in rows]

    def _merge_source_history(
        self,
        promotions: list[dict[str, Any]],
        reused_rows: list[dict[str, Any]],
    ) -> list[SourceHistoricalRunView]:
        by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for row in reused_rows:
            key = (str(row.get("research_run_id") or ""), str(row.get("run_source_id") or ""))
            if not key[0]:
                continue
            by_key[key] = {
                "research_run_id": key[0],
                "run_source_id": key[1] or None,
                "relationship": "reused",
                "source_origin": row.get("source_origin"),
                "source_family": row.get("source_family"),
                "citation_count": int(row.get("citation_count") or 0),
                "evidence_count": int(row.get("evidence_count") or 0),
                "verified": bool(row.get("verified") or 0),
                "trust_score": row.get("trust_score"),
                "task_ids": _parse_json_array(row.get("task_ids_json")),
                "coverage_ids": _parse_json_array(row.get("coverage_ids_json")),
                "created_at": _parse_datetime(row.get("created_at")),
                "updated_at": _parse_datetime(row.get("updated_at")),
                "metadata": _parse_json(row.get("metadata_json")),
            }

        for promotion in promotions:
            run_id = str(promotion.get("research_run_id") or "")
            run_source_id = str(promotion.get("run_source_id") or "")
            if not run_id:
                continue
            key = (run_id, run_source_id)
            existing = by_key.get(key, {})
            metadata = _parse_json(promotion.get("metadata_json"))
            trust_score = metadata.get("trust_score")
            if trust_score is None:
                trust_score = existing.get("trust_score")
            verified = bool(metadata.get("verified")) or bool(existing.get("verified"))
            relationship = (
                "promoted_and_reused"
                if existing.get("relationship") == "reused"
                else "promoted"
            )
            by_key[key] = {
                **existing,
                "research_run_id": run_id,
                "run_source_id": run_source_id or existing.get("run_source_id"),
                "relationship": relationship,
                "promotion_status": promotion.get("promotion_status"),
                "promotion_mode": promotion.get("promotion_mode"),
                "source_origin": promotion.get("source_origin")
                or existing.get("source_origin"),
                "source_family": promotion.get("source_family")
                or existing.get("source_family"),
                "citation_count": max(
                    int(promotion.get("citation_count") or 0),
                    int(existing.get("citation_count") or 0),
                ),
                "evidence_count": max(
                    int(promotion.get("evidence_count") or 0),
                    int(existing.get("evidence_count") or 0),
                ),
                "verified": verified,
                "trust_score": trust_score,
                "task_ids": sorted(
                    set(existing.get("task_ids") or [])
                    | set(_parse_json_array(promotion.get("task_ids_json")))
                ),
                "coverage_ids": sorted(
                    set(existing.get("coverage_ids") or [])
                    | set(_parse_json_array(promotion.get("coverage_ids_json")))
                ),
                "created_at": _parse_datetime(promotion.get("created_at"))
                or existing.get("created_at"),
                "updated_at": _parse_datetime(promotion.get("updated_at"))
                or existing.get("updated_at"),
                "metadata": {**(existing.get("metadata") or {}), **metadata},
            }

        items = [
            SourceHistoricalRunView(**payload)
            for payload in by_key.values()
            if payload.get("research_run_id")
        ]
        return sorted(
            items,
            key=lambda item: (
                item.updated_at.isoformat()
                if item.updated_at
                else item.created_at.isoformat()
                if item.created_at
                else ""
            ),
            reverse=True,
        )

    @staticmethod
    def _build_lifecycle_summary(
        dedupe_keys: list[str],
        historical_runs: list[SourceHistoricalRunView],
    ) -> SourceLifecycleSummaryView:
        promoted = [
            run
            for run in historical_runs
            if run.relationship in {"promoted", "promoted_and_reused"}
        ]
        reused = [
            run
            for run in historical_runs
            if run.relationship in {"reused", "promoted_and_reused"}
        ]
        trust_scores = [
            float(run.trust_score)
            for run in historical_runs
            if run.trust_score is not None
        ]
        return SourceLifecycleSummaryView(
            canonical_url=dedupe_keys[0] if dedupe_keys else None,
            promotion_count=len(promoted),
            historical_run_count=len({run.research_run_id for run in historical_runs}),
            reused_run_count=len({run.research_run_id for run in reused}),
            verified_promotion_count=sum(1 for run in promoted if run.verified),
            total_citation_count=sum(run.citation_count for run in historical_runs),
            total_evidence_count=sum(run.evidence_count for run in historical_runs),
            trust_score=max(trust_scores) if trust_scores else None,
            first_promoted_at=min(
                (run.created_at for run in promoted if run.created_at),
                default=None,
            ),
            last_promoted_at=max(
                (run.updated_at or run.created_at for run in promoted if run.updated_at or run.created_at),
                default=None,
            ),
            last_used_at=max(
                (run.updated_at or run.created_at for run in historical_runs if run.updated_at or run.created_at),
                default=None,
            ),
            promotion_modes=sorted(
                {str(run.promotion_mode) for run in promoted if run.promotion_mode}
            ),
            source_families=sorted(
                {str(run.source_family) for run in historical_runs if run.source_family}
            ),
            url_dedupe_keys=dedupe_keys,
        )

    def _row_to_list_item(self, row) -> SourceListItemView:
        payload = _row_dict(row)
        locator = _parse_json(payload.get("source_locator_json"))
        business_status = str(payload.get("business_status") or "active")
        ingestion_status = str(payload.get("ingestion_status") or "unknown")
        metadata = {
            "business_status": business_status,
            "document_id": payload.get("document_id"),
            "error_code": payload.get("error_code"),
            "error_message": payload.get("error_message"),
            "source_locator": locator,
        }
        return SourceListItemView(
            workspace_source_id=str(payload["workspace_source_id"]),
            source_asset_id=(
                str(payload["current_asset_id"]) if payload.get("current_asset_id") else None
            ),
            display_name=str(payload.get("title") or ""),
            source_type=str(payload.get("source_type") or ""),
            status=ingestion_status,
            ingestion_status=ingestion_status,
            chunk_count=int(payload.get("chunk_count") or 0),
            last_ingestion_job_id=(
                str(payload["last_job_id"]) if payload.get("last_job_id") else None
            ),
            created_at=_parse_datetime(payload.get("created_at")),
            updated_at=_parse_datetime(payload.get("updated_at")),
            is_deleted=business_status == "deleted",
            metadata=metadata,
        )

    def _row_to_job_summary(self, row) -> IngestionJobSummaryView:
        payload = _row_dict(row)
        latest_event = payload.get("latest_event")
        return IngestionJobSummaryView(
            job_id=str(payload["ingestion_job_id"]),
            workspace_source_id=(
                str(payload["workspace_source_id"])
                if payload.get("workspace_source_id")
                else None
            ),
            status=str(payload.get("status") or "unknown"),
            current_stage=str(payload.get("current_stage") or "")
            if payload.get("current_stage")
            else None,
            progress_current=int(payload.get("progress_current") or 0),
            progress_total=int(payload.get("progress_total") or 0),
            created_at=_parse_datetime(payload.get("created_at")),
            started_at=_parse_datetime(payload.get("started_at")),
            completed_at=_parse_datetime(payload.get("completed_at")),
            error_code=str(payload["error_code"]) if payload.get("error_code") else None,
            error_message=(
                str(payload["error_message"]) if payload.get("error_message") else None
            ),
            latest_event=latest_event
            if isinstance(latest_event, IngestionEventSummaryView)
            else None,
        )

    def _list_active_jobs(self, workspace_id: str, conn) -> list[IngestionJobSummaryView]:
        rows = conn.execute(
            "SELECT ij.* FROM ingestion_jobs ij "
            "JOIN workspace_sources ws ON ws.workspace_source_id = ij.workspace_source_id "
            "WHERE ws.workspace_id = ? AND ij.status NOT IN ('completed','failed','cancelled') "
            "ORDER BY ij.created_at DESC LIMIT 50",
            (workspace_id,),
        ).fetchall()
        latest_by_job = self._latest_events_for_jobs(
            [str(row["ingestion_job_id"]) for row in rows],
            conn,
        )
        jobs: list[IngestionJobSummaryView] = []
        for row in rows:
            payload = _row_dict(row)
            payload["latest_event"] = latest_by_job.get(str(row["ingestion_job_id"]))
            jobs.append(self._row_to_job_summary(payload))
        return jobs

    def _list_recent_events(
        self, workspace_id: str, conn
    ) -> list[IngestionEventSummaryView]:
        rows = conn.execute(
            f"""
            SELECT ie.*
            FROM ingestion_events ie
            JOIN ingestion_jobs ij
              ON ij.ingestion_job_id = ie.ingestion_job_id
            JOIN workspace_sources ws
              ON ws.workspace_source_id = ij.workspace_source_id
            WHERE ws.workspace_id = ?
            ORDER BY ie.created_at DESC, {_INGESTION_EVENT_ORDER_SQL} DESC,
                     ie.ingestion_event_id DESC
            LIMIT 20
            """,
            (workspace_id,),
        ).fetchall()
        return [self._row_to_event_summary(row) for row in rows]

    def _list_source_events(
        self, workspace_source_id: str, conn
    ) -> list[IngestionEventSummaryView]:
        rows = conn.execute(
            f"""
            SELECT ie.*
            FROM ingestion_events ie
            JOIN ingestion_jobs ij
              ON ij.ingestion_job_id = ie.ingestion_job_id
            WHERE ij.workspace_source_id = ?
            ORDER BY ie.created_at ASC, {_INGESTION_EVENT_ORDER_SQL} ASC,
                     ie.ingestion_event_id ASC
            LIMIT 100
            """,
            (workspace_source_id,),
        ).fetchall()
        return [self._row_to_event_summary(row) for row in rows]

    def _latest_events_for_jobs(
        self, job_ids: list[str], conn
    ) -> dict[str, IngestionEventSummaryView]:
        if not job_ids:
            return {}
        placeholders = ",".join("?" for _ in job_ids)
        rows = conn.execute(
            f"""
            SELECT ie.*
            FROM ingestion_events ie
            JOIN (
                SELECT ingestion_job_id, MAX(created_at) AS max_created_at
                FROM ingestion_events
                WHERE ingestion_job_id IN ({placeholders})
                GROUP BY ingestion_job_id
            ) latest
              ON latest.ingestion_job_id = ie.ingestion_job_id
             AND latest.max_created_at = ie.created_at
            ORDER BY ie.created_at ASC, {_INGESTION_EVENT_ORDER_SQL} ASC,
                     ie.ingestion_event_id ASC
            """,
            tuple(job_ids),
        ).fetchall()
        latest_by_job: dict[str, IngestionEventSummaryView] = {}
        for row in rows:
            event = self._row_to_event_summary(row)
            latest_by_job[event.job_id] = event
        return latest_by_job

    def _row_to_event_summary(self, row) -> IngestionEventSummaryView:
        payload = _row_dict(row)
        event_type = str(payload.get("event_type") or "unknown")
        event_payload = _parse_json(payload.get("payload_json"))
        return IngestionEventSummaryView(
            event_id=str(payload["ingestion_event_id"]),
            job_id=str(payload["ingestion_job_id"]),
            event_type=event_type,
            created_at=_parse_datetime(payload.get("created_at")),
            status=_event_status(event_type),
            severity=_event_severity(event_type),
            message=_event_message(event_type, event_payload),
            stage=_event_stage(event_type, event_payload),
            payload=event_payload,
        )

    @staticmethod
    def _compute_totals(
        sources: list[SourceListItemView], jobs: list[IngestionJobSummaryView]
    ) -> SourceLibraryTotals:
        ready = sum(1 for s in sources if s.status == "ready")
        failed = sum(1 for s in sources if s.status == "failed")
        ingesting = sum(1 for s in sources if s.status == "ingesting")
        pending = sum(1 for s in sources if s.status in {"pending", "queued"})
        total_chunks = sum(s.chunk_count or 0 for s in sources)
        if not sources:
            health_status = "empty"
        elif failed:
            health_status = "attention_needed"
        elif jobs or ingesting or pending:
            health_status = "ingesting"
        else:
            health_status = "healthy"
        return SourceLibraryTotals(
            total_sources=len(sources),
            ready_sources=ready,
            failed_sources=failed,
            ingesting_sources=ingesting,
            pending_sources=pending,
            running_jobs=len(jobs),
            total_chunks=total_chunks,
            health_status=health_status,
        )

    @staticmethod
    def _get_chunk_preview(
        *, workspace_id: str, document_id: str | None
    ) -> list[ChunkPreviewItem]:
        if not document_id:
            return []
        storage = LocalStorageAdapter(get_data_dir())
        evidence_factory = WorkspaceEvidenceStoreFactory(
            storage=storage,
            path_resolver=WorkspacePathResolver(),
        )
        health = evidence_factory.health_check(workspace_id)
        if not health.exists or not health.readable:
            return []
        store = evidence_factory.open(workspace_id)
        chunks = store.get_chunks_by_document(document_id)[:8]
        return [
            ChunkPreviewItem(
                chunk_id=chunk.chunk_id,
                text_preview=chunk.text[:900],
                token_count=chunk.token_count,
                page_number=chunk.page_num,
                section_title=chunk.section_title,
                metadata=chunk.metadata,
            )
            for chunk in chunks
        ]

    @staticmethod
    def _get_evidence_preview(
        *, workspace_id: str, document_id: str | None
    ) -> list[EvidencePreviewItem]:
        if not document_id:
            return []
        storage = LocalStorageAdapter(get_data_dir())
        evidence_factory = WorkspaceEvidenceStoreFactory(
            storage=storage,
            path_resolver=WorkspacePathResolver(),
        )
        health = evidence_factory.health_check(workspace_id)
        if not health.exists or not health.readable:
            return []
        store = evidence_factory.open(workspace_id)
        document = store.get_document(document_id)
        chunks = store.get_chunks_by_document(document_id)[:8]
        return [
            EvidencePreviewItem(
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                source_title=document.title if document else None,
                source_family=document.source_family if document else None,
                citation_safe=document.citation_safe if document else False,
                text_preview=chunk.text[:900],
                token_count=chunk.token_count,
                page_number=chunk.page_num,
                section_title=chunk.section_title,
                metadata={
                    **chunk.metadata,
                    "document": document.metadata if document else {},
                    "domain": document.domain if document else None,
                    "publisher": document.publisher if document else None,
                    "source_quality_tier": document.source_quality_tier
                    if document
                    else None,
                },
            )
            for chunk in chunks
        ]
