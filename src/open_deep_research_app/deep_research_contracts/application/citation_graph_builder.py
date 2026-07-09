"""Build report-level citation/evidence graph rows from report artifacts."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.models import (
    ReportCitationGraphItem,
)
from open_deep_research_app.deep_research_contracts.infrastructure.artifact_reader import (
    read_first_json,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    ReportCitationGraphRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


def _load_json(value: str | None, default):
    if not value:
        return default
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError:
        return default
    return loaded if isinstance(loaded, type(default)) else default


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _unique(values: list[Any]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value is None:
            continue
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


class CitationGraphBuilder:
    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = ReportCitationGraphRepository(db_path)

    def build_for_report(self, report_version_id: str) -> list[ReportCitationGraphItem]:
        report = self._report(report_version_id)
        if report is None:
            return []
        attempt = self._preferred_attempt(report_version_id, report["root_run_id"])
        trace_dir = attempt.get("trace_dir") if attempt else None
        document_to_run_source = self._run_source_by_document(report["root_run_id"])

        rows = self._citation_rows_from_report_artifact(report_version_id)
        resolution_source = "report_citation_map"
        if not rows:
            rows = self._citation_rows_from_trace(trace_dir)
            resolution_source = "citation_render_trace"
        if rows:
            rows = self._enrich_rows_from_evidence_index(report_version_id, rows)

        items = [
            self._item_from_row(
                report=report,
                row=row,
                index=index,
                document_to_run_source=document_to_run_source,
                resolution_source=resolution_source,
            )
            for index, row in enumerate(rows, start=1)
        ]
        if not items:
            items = [self._unresolved_item(report, "citation graph source artifacts missing")]
        return self._repo.replace_for_report(report_version_id, items)

    def _citation_rows_from_report_artifact(
        self,
        report_version_id: str,
    ) -> list[dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json
                   FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'citation_map'
                   ORDER BY created_at DESC LIMIT 1""",
                (report_version_id,),
            ).fetchone()
        payload = _load_json(row["content_json"], {}) if row and row["content_json"] else {}
        citations = payload.get("citations") if isinstance(payload, dict) else []
        return [item for item in _as_list(citations) if isinstance(item, dict)]

    def _enrich_rows_from_evidence_index(
        self,
        report_version_id: str,
        rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        evidence_by_ref = self._evidence_index_by_ref(report_version_id)
        if not evidence_by_ref:
            return rows
        enriched: list[dict[str, Any]] = []
        for row in rows:
            ref = str(row.get("global_evidence_ref") or row.get("global_ref") or "")
            evidence = evidence_by_ref.get(ref)
            if not evidence:
                enriched.append(row)
                continue
            chunk_id = evidence.get("chunk_id")
            document_id = evidence.get("document_id")
            source_refs = _as_list(evidence.get("source_refs"))
            merged = {
                **evidence,
                **row,
                "chunk_id": row.get("chunk_id") or chunk_id,
                "document_id": row.get("document_id") or document_id,
                "chunk_ids": _unique(
                    _as_list(row.get("chunk_ids"))
                    + ([chunk_id] if chunk_id else [])
                ),
                "document_ids": _unique(
                    _as_list(row.get("document_ids"))
                    + ([document_id] if document_id else [])
                ),
                "source_refs": _as_list(row.get("source_refs")) or source_refs,
                "citation_safe": row.get("citation_safe", evidence.get("citation_safe", True)),
                "claim_bindable": row.get("claim_bindable", evidence.get("claim_bindable", True)),
                "selected_for_writer": row.get(
                    "selected_for_writer",
                    evidence.get("selected_for_writer", False),
                ),
            }
            enriched.append(merged)
        return enriched

    def _evidence_index_by_ref(
        self,
        report_version_id: str,
    ) -> dict[str, dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json
                   FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'evidence_index'
                   ORDER BY created_at DESC LIMIT 1""",
                (report_version_id,),
            ).fetchone()
        payload = _load_json(row["content_json"], {}) if row and row["content_json"] else {}
        entries = payload.get("entries") if isinstance(payload, dict) else []
        result: dict[str, dict[str, Any]] = {}
        for entry in _as_list(entries):
            if not isinstance(entry, dict):
                continue
            refs = [
                entry.get("global_ref"),
                entry.get("global_evidence_ref"),
                entry.get("evidence_id"),
            ]
            for ref in refs:
                if ref:
                    result[str(ref)] = entry
        return result

    def _citation_rows_from_trace(self, trace_dir: str | Path | None) -> list[dict[str, Any]]:
        payload = read_first_json(
            filename="citation_render_trace.json",
            trace_dir=trace_dir,
            artifact_dir=None,
        ) or {}
        if not isinstance(payload, dict):
            return []
        references = [item for item in _as_list(payload.get("references")) if isinstance(item, dict)]
        if references:
            return references
        rendered_text = str(payload.get("rendered_text") or "")
        markers = _unique(re.findall(r"\[(?:E\d+|\d+)\]", rendered_text))
        return [{"citation_key": marker.strip("[]"), "marker": marker} for marker in markers]

    def _item_from_row(
        self,
        *,
        report: dict[str, Any],
        row: dict[str, Any],
        index: int,
        document_to_run_source: dict[str, str],
        resolution_source: str,
    ) -> ReportCitationGraphItem:
        now = datetime.now(UTC)
        citation_key = str(
            row.get("citation_key")
            or row.get("id")
            or row.get("marker")
            or f"citation:{index}"
        )
        chunk_ids = _unique(
            _as_list(row.get("chunk_ids"))
            + _as_list(row.get("chunks"))
            + ([row.get("chunk_id")] if row.get("chunk_id") else [])
        )
        document_ids = _unique(
            _as_list(row.get("document_ids"))
            + _as_list(row.get("documents"))
            + ([row.get("document_id")] if row.get("document_id") else [])
            + [chunk_id.split("_C", 1)[0].split("_P", 1)[0] for chunk_id in chunk_ids]
        )
        run_source_ids = _unique(
            _as_list(row.get("run_source_ids"))
            + [document_to_run_source.get(document_id) for document_id in document_ids]
        )
        source_refs = self._source_refs(row, document_ids, run_source_ids)
        resolved = bool(chunk_ids or document_ids or run_source_ids)
        citation_safe = row.get("citation_safe")
        if citation_safe is None:
            citation_safe = resolved
        claim_bindable = row.get("claim_bindable")
        if claim_bindable is False:
            citation_safe = False
        return ReportCitationGraphItem(
            citation_graph_item_id=uuid7_str(),
            workspace_id=report["workspace_id"],
            report_version_id=report["report_version_id"],
            root_run_id=report["root_run_id"],
            citation_key=citation_key,
            marker=str(row.get("marker") or row.get("citation_marker") or citation_key),
            report_anchor=row.get("report_anchor") or row.get("section_id"),
            claim_ids=_unique(_as_list(row.get("claim_ids"))),
            chunk_ids=chunk_ids,
            document_ids=document_ids,
            run_source_ids=run_source_ids,
            source_refs=source_refs,
            citation_safe=bool(citation_safe),
            verified=bool(row.get("verified")),
            resolution_status="canonical" if resolved else "unresolved",
            resolution_source=resolution_source,
            metadata={"raw": row},
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def _source_refs(
        row: dict[str, Any],
        document_ids: list[str],
        run_source_ids: list[str],
    ) -> list[dict[str, Any]]:
        refs = [item for item in _as_list(row.get("source_refs")) if isinstance(item, dict)]
        if refs:
            return refs
        if row.get("url") or row.get("source_url") or row.get("title"):
            return [
                {
                    "url": row.get("url") or row.get("source_url"),
                    "title": row.get("title"),
                    "domain": row.get("domain") or row.get("source_domain"),
                }
            ]
        return [
            {"document_id": document_id, "run_source_id": run_source_id}
            for document_id, run_source_id in zip(
                document_ids,
                run_source_ids + [None] * len(document_ids),
                strict=False,
            )
        ]

    def _report(self, report_version_id: str) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM report_versions WHERE report_version_id = ?",
                (report_version_id,),
            ).fetchone()
        return dict(row) if row else None

    def _preferred_attempt(
        self,
        report_version_id: str,
        root_run_id: str,
    ) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT ra.*
                   FROM report_version_sources rvs
                   JOIN research_attempts ra ON ra.attempt_id = rvs.attempt_id
                   WHERE rvs.report_version_id = ?
                   ORDER BY CASE WHEN rvs.research_run_id = ? THEN 0 ELSE 1 END,
                            rvs.selection_order ASC,
                            ra.attempt_number DESC
                   LIMIT 1""",
                (report_version_id, root_run_id),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    """SELECT *
                       FROM research_attempts
                       WHERE research_run_id = ?
                       ORDER BY attempt_number DESC
                       LIMIT 1""",
                    (root_run_id,),
                ).fetchone()
        return dict(row) if row else None

    def _run_source_by_document(self, root_run_id: str) -> dict[str, str]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT document_id, run_source_id
                   FROM research_run_sources
                   WHERE research_run_id = ? AND document_id IS NOT NULL""",
                (root_run_id,),
            ).fetchall()
        return {str(row["document_id"]): str(row["run_source_id"]) for row in rows}

    @staticmethod
    def _unresolved_item(
        report: dict[str, Any],
        reason: str,
    ) -> ReportCitationGraphItem:
        now = datetime.now(UTC)
        return ReportCitationGraphItem(
            citation_graph_item_id=uuid7_str(),
            workspace_id=report["workspace_id"],
            report_version_id=report["report_version_id"],
            root_run_id=report["root_run_id"],
            citation_key="unresolved:citations",
            marker=None,
            report_anchor=None,
            claim_ids=[],
            chunk_ids=[],
            document_ids=[],
            run_source_ids=[],
            source_refs=[],
            citation_safe=False,
            verified=False,
            resolution_status="artifact_missing",
            resolution_source="none",
            metadata={"reason": reason},
            created_at=now,
            updated_at=now,
        )
