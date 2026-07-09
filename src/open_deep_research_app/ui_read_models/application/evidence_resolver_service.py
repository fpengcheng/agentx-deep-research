"""Evidence resolver service — resolve citation/evidence refs to display data."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
)
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.ui_read_models.domain.models import (
    EvidenceResolveBatchView,
    EvidenceResolveTarget,
    EvidenceResolveView,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

logger = logging.getLogger(__name__)


def _row_value(row: sqlite3.Row, key: str, default: Any = None) -> Any:
    return row[key] if key in row.keys() else default


def _citation_aliases(value: str) -> set[str]:
    raw = str(value or "").strip()
    if not raw:
        return set()
    aliases = {raw}
    stripped = raw.strip("[]")
    if stripped:
        aliases.add(stripped)
        aliases.add(f"[{stripped}]")
    if stripped.upper().startswith("C") and stripped[1:].isdigit():
        aliases.add(stripped[1:])
        aliases.add(f"[{stripped[1:]}]")
    elif stripped.isdigit():
        aliases.add(f"C{stripped}")
        aliases.add(f"[C{stripped}]")
    return aliases


class EvidenceResolverService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path
        self._attempt_repo = ResearchAttemptRepository(db_path)

    def resolve_batch(
        self, workspace_id: str, targets: list[EvidenceResolveTarget]
    ) -> EvidenceResolveBatchView:
        results = [self._resolve_one(workspace_id, t) for t in targets]
        return EvidenceResolveBatchView(results=results)

    def _resolve_one(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        try:
            if target.kind == "global_evidence_ref":
                return self._resolve_evref(workspace_id, target)
            if target.kind == "report_citation":
                return self._resolve_report_citation(workspace_id, target)
            if target.kind == "message_citation":
                return self._resolve_message_citation(workspace_id, target)
            if target.kind == "chunk":
                return self._resolve_chunk(workspace_id, target)
            if target.kind == "verification_finding":
                return self._resolve_finding(workspace_id, target)
            return self._unresolved(target, "UNSUPPORTED_KIND")
        except Exception as exc:
            logger.warning("Evidence resolve failed: %s", exc, exc_info=True)
            return self._unresolved(target, "RESOLVE_ERROR")

    # ------------------------------------------------------------------
    # global_evidence_ref: evref://run_id/attempt_id/evidence_id
    # ------------------------------------------------------------------
    def _resolve_evref(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        ref = target.ref or ""
        parts = ref.replace("evref://", "").split("/")
        if len(parts) < 2:
            return self._unresolved(target, "INVALID_REF_FORMAT")

        run_id = parts[0]
        attempt_id = parts[1] if len(parts) >= 3 else None
        evidence_id = parts[-1]

        with get_connection(self._db_path) as conn:
            # Verify run belongs to workspace
            run_row = conn.execute(
                "SELECT workspace_id FROM research_runs WHERE research_run_id = ?",
                (run_id,),
            ).fetchone()
            if not run_row or run_row[0] != workspace_id:
                return self._unresolved(target, "EVIDENCE_SCOPE_VIOLATION")

        attempt = None
        with get_connection(self._db_path) as conn:
            if attempt_id:
                att_row = conn.execute(
                    "SELECT attempt_id FROM research_attempts "
                    "WHERE research_run_id = ? AND attempt_id = ? "
                    "AND status = 'completed'",
                    (run_id, attempt_id),
                ).fetchone()
            else:
                att_row = conn.execute(
                    "SELECT attempt_id FROM research_attempts "
                    "WHERE research_run_id = ? AND status = 'completed' "
                    "ORDER BY attempt_number DESC LIMIT 1",
                    (run_id,),
                ).fetchone()
        if att_row:
            attempt = self._attempt_repo.get(att_row[0])
        if attempt is None or not attempt.evidence_store_path:
            return self._unresolved(target, "EVIDENCE_NOT_FOUND")

        ev_conn: sqlite3.Connection | None = None
        try:
            ev_conn = sqlite3.connect(attempt.evidence_store_path)
            ev_conn.row_factory = sqlite3.Row
            ev_row = None
            if evidence_id.isdigit():
                ev_row = ev_conn.execute(
                    "SELECT * FROM evidence WHERE id = ?", (int(evidence_id),)
                ).fetchone()
            else:
                ev_row = self._evidence_row_for_chunk_id(ev_conn, evidence_id)
                if ev_row is None:
                    chunk_view = self._resolve_chunk_from_run_store(
                        target=target,
                        run_id=run_id,
                        attempt_id=attempt_id,
                        ref=ref,
                        ev_conn=ev_conn,
                        chunk_id=evidence_id,
                    )
                    if chunk_view is not None:
                        return chunk_view
        except sqlite3.Error:
            return self._unresolved(target, "EVIDENCE_DB_ERROR")

        if ev_row is None:
            if ev_conn is not None:
                ev_conn.close()
            return self._unresolved(target, "EVIDENCE_NOT_FOUND")

        metadata = self._extract_metadata(ev_row)
        metadata.setdefault("research_run_id", run_id)
        if attempt_id:
            metadata.setdefault("attempt_id", attempt_id)
        citation_anchor = metadata.get("citation_anchor")
        if not isinstance(citation_anchor, dict):
            citation_anchor = {}
        chunk_id = (
            str(
                _row_value(ev_row, "chunk_id")
                or metadata.get("chunk_id")
                or metadata.get("citation_chunk_id")
                or citation_anchor.get("chunk_id")
                or ""
            ).strip()
            or None
        )
        if chunk_id and ev_conn is not None:
            metadata.update(self._chunk_document_metadata(ev_conn, chunk_id))
        if ev_conn is not None:
            ev_conn.close()
        document_id = (
            str(metadata.get("document_id"))
            if metadata.get("document_id")
            else None
        )
        title = str(_row_value(ev_row, "title") or "").strip()
        source_url = str(_row_value(ev_row, "source_url") or "").strip()
        provider = _row_value(ev_row, "search_provider")
        source_family = str(metadata.get("source_family") or "").strip()
        source_refs = []
        if source_url or title:
            source_refs.append(
                {
                    "url": source_url,
                    "title": title,
                    "source_type": source_family or provider,
                    "provider": provider,
                    "query": _row_value(ev_row, "query"),
                    "task_id": _row_value(ev_row, "task_id"),
                }
            )

        return EvidenceResolveView(
            target=target,
            resolved=True,
            evidence_id=str(_row_value(ev_row, "id")),
            source_title=title or None,
            chunk_id=chunk_id,
            chunk_ids=[chunk_id] if chunk_id else [],
            document_id=document_id,
            document_ids=[document_id] if document_id else [],
            source_refs=source_refs,
            text=str(
                _row_value(ev_row, "chunk_text")
                or _row_value(ev_row, "summary")
                or ""
            )[:500],
            score=_row_value(ev_row, "score"),
            provider=provider,
            is_external_source=(
                bool(_row_value(ev_row, "is_external_source"))
                if _row_value(ev_row, "is_external_source") is not None
                else None
            ),
            source_type=source_family or str(provider or "") or None,
            global_evidence_ref=ref,
            trace_status="chunk_bound" if chunk_id else "source_level_only",
            metadata=metadata,
        )

    @staticmethod
    def _evidence_row_for_chunk_id(
        ev_conn: sqlite3.Connection, chunk_id: str
    ) -> sqlite3.Row | None:
        try:
            row = ev_conn.execute(
                """
                SELECT *
                FROM evidence
                WHERE json_extract(metadata, '$.chunk_id') = ?
                   OR json_extract(metadata, '$.citation_anchor.chunk_id') = ?
                ORDER BY selected_for_writer DESC, id ASC
                LIMIT 1
                """,
                (chunk_id, chunk_id),
            ).fetchone()
            if row is not None:
                return row
        except sqlite3.Error:
            pass
        escaped = chunk_id.replace("%", "\\%").replace("_", "\\_")
        try:
            return ev_conn.execute(
                """
                SELECT *
                FROM evidence
                WHERE metadata LIKE ? ESCAPE '\\'
                ORDER BY selected_for_writer DESC, id ASC
                LIMIT 1
                """,
                (f'%"{escaped}"%',),
            ).fetchone()
        except sqlite3.Error:
            return None

    def _resolve_chunk_from_run_store(
        self,
        *,
        target: EvidenceResolveTarget,
        run_id: str,
        attempt_id: str | None,
        ref: str,
        ev_conn: sqlite3.Connection,
        chunk_id: str,
    ) -> EvidenceResolveView | None:
        try:
            chunk_row = ev_conn.execute(
                "SELECT * FROM evidence_chunks WHERE chunk_id = ?",
                (chunk_id,),
            ).fetchone()
        except sqlite3.Error:
            return None
        if chunk_row is None:
            return None

        document_id = str(_row_value(chunk_row, "document_id") or "").strip()
        document_row = None
        if document_id:
            try:
                document_row = ev_conn.execute(
                    "SELECT * FROM documents WHERE document_id = ?",
                    (document_id,),
                ).fetchone()
            except sqlite3.Error:
                document_row = None
        chunk_metadata = _json_load(_row_value(chunk_row, "metadata_json"), {})
        document_metadata = (
            _json_load(_row_value(document_row, "metadata_json"), {})
            if document_row
            else {}
        )
        title = (
            str(_row_value(document_row, "title"))
            if document_row and _row_value(document_row, "title")
            else None
        )
        source_url = (
            str(
                _row_value(document_row, "canonical_url")
                or _row_value(document_row, "original_url")
                or ""
            ).strip()
            if document_row
            else ""
        )
        source_family = (
            str(_row_value(document_row, "source_family"))
            if document_row and _row_value(document_row, "source_family")
            else None
        )
        source_refs = []
        if title or source_url or document_id:
            source_refs.append(
                {
                    "url": source_url,
                    "title": title,
                    "source_type": source_family,
                    "source_family": source_family,
                    "document_id": document_id,
                }
            )
        return EvidenceResolveView(
            target=target,
            resolved=True,
            chunk_id=chunk_id,
            chunk_ids=[chunk_id],
            document_id=document_id or None,
            document_ids=[document_id] if document_id else [],
            source_title=title,
            source_type=source_family,
            source_refs=source_refs,
            text=str(_row_value(chunk_row, "text") or "")[:1000],
            global_evidence_ref=ref,
            trace_status="chunk_bound",
            metadata={
                **chunk_metadata,
                "document": document_metadata,
                "document_id": document_id,
                "research_run_id": run_id,
                **({"attempt_id": attempt_id} if attempt_id else {}),
            },
        )

    # ------------------------------------------------------------------
    # report_citation: citation_key + report_version_id
    # ------------------------------------------------------------------
    def _resolve_report_citation(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        rv_id = target.report_version_id
        citation_key = target.citation_key or target.ref or ""

        if not rv_id:
            return self._unresolved(target, "MISSING_REPORT_VERSION_ID")

        with get_connection(self._db_path) as conn:
            rv_row = conn.execute(
                "SELECT workspace_id FROM report_versions WHERE report_version_id = ?",
                (rv_id,),
            ).fetchone()
            if not rv_row or rv_row[0] != workspace_id:
                return self._unresolved(target, "EVIDENCE_SCOPE_VIOLATION")

            graph_view = self._resolve_report_citation_graph_item(
                conn, workspace_id, target, rv_id, citation_key
            )
            if graph_view is not None:
                return graph_view

            # Load citation_map
            cmap_row = conn.execute(
                "SELECT content_json FROM report_version_artifacts "
                "WHERE report_version_id = ? AND artifact_type = 'citation_map' "
                "ORDER BY created_at DESC LIMIT 1",
                (rv_id,),
            ).fetchone()
            if not cmap_row or not cmap_row[0]:
                return self._unresolved(target, "CITATION_MAP_NOT_FOUND")

            try:
                cmap = json.loads(cmap_row[0])
                citations = cmap.get("citations", [])
                requested_aliases = _citation_aliases(citation_key)
                for cit in citations:
                    marker_aliases = _citation_aliases(str(cit.get("marker") or ""))
                    key_aliases = _citation_aliases(
                        str(
                            cit.get("citation_key")
                            or cit.get("citationKey")
                            or cit.get("key")
                            or ""
                        )
                    )
                    ref = str(cit.get("global_evidence_ref") or "")
                    if (
                        requested_aliases & marker_aliases
                        or requested_aliases & key_aliases
                        or ref == citation_key
                    ):
                        ref = cit.get("global_evidence_ref", "")
                        if not ref:
                            return self._unresolved(target, "EVIDENCE_REF_NOT_FOUND")
                        return self._resolve_evref(
                            workspace_id,
                            EvidenceResolveTarget(
                                kind="global_evidence_ref", ref=ref
                            ),
                        )
            except (json.JSONDecodeError, TypeError):
                pass

        return self._unresolved(target, "CITATION_NOT_FOUND")

    def _resolve_report_citation_graph_item(
        self,
        conn: sqlite3.Connection,
        workspace_id: str,
        target: EvidenceResolveTarget,
        report_version_id: str,
        citation_key: str,
    ) -> EvidenceResolveView | None:
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='report_citation_graph_items'"
        ).fetchone()
        if table_exists is None:
            return None

        rows = conn.execute(
            """
            SELECT *
            FROM report_citation_graph_items
            WHERE workspace_id = ? AND report_version_id = ?
            ORDER BY created_at DESC
            """,
            (workspace_id, report_version_id),
        ).fetchall()
        requested_aliases = _citation_aliases(citation_key)
        matched = None
        for row in rows:
            row_aliases = _citation_aliases(str(_row_value(row, "citation_key") or ""))
            row_aliases |= _citation_aliases(str(_row_value(row, "marker") or ""))
            if requested_aliases & row_aliases:
                matched = row
                break
        if matched is None:
            return None

        chunk_ids = _json_list(_row_value(matched, "chunk_ids_json"))
        document_ids = _json_list(_row_value(matched, "document_ids_json"))
        claim_ids = _json_list(_row_value(matched, "claim_ids_json"))
        run_source_ids = _json_list(_row_value(matched, "run_source_ids_json"))
        source_refs = _json_list_of_dicts(_row_value(matched, "source_refs_json"))
        graph_metadata = _json_load(_row_value(matched, "metadata_json"), {})
        root_run_id = str(_row_value(matched, "root_run_id") or "")
        citation_key_value = str(_row_value(matched, "citation_key") or citation_key)
        marker = _row_value(matched, "marker")
        report_anchor = _row_value(matched, "report_anchor")
        resolution_status = str(_row_value(matched, "resolution_status") or "")
        resolution_source = str(_row_value(matched, "resolution_source") or "")

        chunk_payload = self._first_run_chunk_payload(root_run_id, chunk_ids)
        source_title = chunk_payload.get("source_title") or _source_ref_value(
            source_refs, "title", "source_title", "display_name"
        )
        source_type = chunk_payload.get("source_type") or _source_ref_value(
            source_refs, "source_type", "source_family", "origin"
        )
        document_id = chunk_payload.get("document_id") or (
            document_ids[0] if document_ids else None
        )
        workspace_source = self._workspace_source_for_document(
            conn,
            workspace_id=workspace_id,
            document_id=str(document_id or ""),
        )
        workspace_source_id = workspace_source.get("workspace_source_id")
        source_asset_id = workspace_source.get("current_asset_id")
        if workspace_source_id:
            for source_ref in source_refs:
                if not source_ref.get("workspace_source_id"):
                    source_ref["workspace_source_id"] = workspace_source_id
        trace_status = "chunk_bound" if chunk_ids else "source_level_only"
        if not chunk_ids and not document_ids and not source_refs:
            trace_status = "citation_only"

        metadata = {
            "citation_trace": {
                "citation_graph_item_id": _row_value(
                    matched, "citation_graph_item_id"
                ),
                "citation_key": citation_key_value,
                "marker": marker,
                "report_anchor": report_anchor,
                "root_run_id": root_run_id,
                "claim_ids": claim_ids,
                "chunk_ids": chunk_ids,
                "document_ids": document_ids,
                "run_source_ids": run_source_ids,
                "source_refs": source_refs,
                "trace_status": trace_status,
                "resolution_status": resolution_status,
                "resolution_source": resolution_source,
            },
            **graph_metadata,
        }
        if chunk_payload.get("metadata"):
            metadata["chunk"] = chunk_payload["metadata"]
        if chunk_payload.get("document"):
            metadata["document"] = chunk_payload["document"]

        return EvidenceResolveView(
            target=target,
            resolved=True,
            source_title=source_title,
            source_type=source_type,
            workspace_source_id=workspace_source_id,
            source_asset_id=source_asset_id,
            chunk_id=chunk_ids[0] if chunk_ids else None,
            chunk_ids=chunk_ids,
            document_id=document_id,
            document_ids=document_ids,
            claim_ids=claim_ids,
            citation_key=citation_key_value,
            citation_marker=str(marker) if marker else None,
            report_anchor=str(report_anchor) if report_anchor else None,
            source_refs=source_refs,
            trace_status=trace_status,
            resolution_status=resolution_status,
            resolution_source=resolution_source,
            citation_safe=bool(_row_value(matched, "citation_safe")),
            verified=bool(_row_value(matched, "verified")),
            text=chunk_payload.get("text"),
            metadata=metadata,
        )

    @staticmethod
    def _workspace_source_for_document(
        conn: sqlite3.Connection,
        *,
        workspace_id: str,
        document_id: str,
    ) -> dict[str, Any]:
        if not document_id:
            return {}
        row = conn.execute(
            """
            SELECT workspace_source_id, current_asset_id
            FROM workspace_sources
            WHERE workspace_id = ? AND document_id = ?
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (workspace_id, document_id),
        ).fetchone()
        return dict(row) if row else {}

    # ------------------------------------------------------------------
    # message_citation
    # ------------------------------------------------------------------
    def _resolve_message_citation(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        citation_id = target.id or target.ref or ""
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT mc.global_evidence_ref, mc.chunk_id, mc.source_title, "
                "mc.source_type, mc.text_snapshot, mc.document_id, "
                "mc.workspace_source_id, m.conversation_id "
                "FROM message_citations mc "
                "JOIN messages m ON m.message_id = mc.assistant_message_id "
                "WHERE mc.citation_id = ?",
                (citation_id,),
            ).fetchone()
            if not row:
                return self._unresolved(target, "CITATION_NOT_FOUND")

            # Verify conversation belongs to workspace
            conv_row = conn.execute(
                "SELECT workspace_id FROM conversations WHERE conversation_id = ?",
                (row[7],),
            ).fetchone()
            if not conv_row or conv_row[0] != workspace_id:
                return self._unresolved(target, "EVIDENCE_SCOPE_VIOLATION")

            # If we have a global_evidence_ref, resolve through it
            ref = row[0] or ""
            if ref.startswith("evref://"):
                return self._resolve_evref(
                    workspace_id,
                    EvidenceResolveTarget(kind="global_evidence_ref", ref=ref),
                )

            # Fallback: use chunk local data from citation
            return EvidenceResolveView(
                target=target, resolved=True,
                chunk_id=str(row[1]) if row[1] else None,
                chunk_ids=[str(row[1])] if row[1] else [],
                document_id=str(row[5]) if row[5] else None,
                document_ids=[str(row[5])] if row[5] else [],
                source_title=str(row[2]) if row[2] else None,
                source_type=str(row[3]) if row[3] else None,
                text=str(row[4]) if row[4] else None,
                workspace_source_id=str(row[6]) if row[6] else None,
                trace_status="chunk_bound" if row[1] else "source_level_only",
            )

    # ------------------------------------------------------------------
    # chunk
    # ------------------------------------------------------------------
    def _resolve_chunk(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        chunk_id = target.id or target.ref or ""
        if not chunk_id:
            return self._unresolved(target, "CHUNK_NOT_FOUND")
        storage = LocalStorageAdapter(get_data_dir())
        evidence_factory = WorkspaceEvidenceStoreFactory(
            storage=storage,
            path_resolver=WorkspacePathResolver(),
        )
        health = evidence_factory.health_check(workspace_id)
        if not health.exists or not health.readable:
            return self._unresolved(target, "CHUNK_NOT_FOUND")
        store = evidence_factory.open(workspace_id)
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            return self._unresolved(target, "CHUNK_NOT_FOUND")
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT ws.workspace_source_id, ws.title, ws.source_type, "
                "sa.asset_id "
                "FROM workspace_sources ws "
                "LEFT JOIN source_assets sa ON sa.asset_id = ws.current_asset_id "
                "WHERE ws.workspace_id = ? AND ws.document_id = ?",
                (workspace_id, chunk.document_id),
            ).fetchone()
            if not row:
                return self._unresolved(target, "CHUNK_NOT_FOUND")
        return EvidenceResolveView(
            target=target, resolved=True,
            chunk_id=chunk_id,
            chunk_ids=[chunk_id],
            document_id=chunk.document_id,
            document_ids=[chunk.document_id],
            workspace_source_id=row[0],
            source_title=row[1],
            source_type=row[2],
            source_asset_id=row[3],
            text=chunk.text[:500],
            metadata={
                **chunk.metadata,
                "document_id": chunk.document_id,
            },
        )

    # ------------------------------------------------------------------
    # verification_finding
    # ------------------------------------------------------------------
    def _resolve_finding(
        self, workspace_id: str, target: EvidenceResolveTarget
    ) -> EvidenceResolveView:
        finding_id = target.id or target.ref or ""
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT vf.finding_id, vf.message, vr.workspace_id "
                "FROM verification_findings vf "
                "JOIN verification_runs vr ON vr.verification_run_id = vf.verification_run_id "
                "WHERE vf.finding_id = ?",
                (finding_id,),
            ).fetchone()
            if not row:
                return self._unresolved(target, "FINDING_NOT_FOUND")
            if row[2] != workspace_id:
                return self._unresolved(target, "EVIDENCE_SCOPE_VIOLATION")
        return EvidenceResolveView(
            target=target, resolved=True,
            metadata={"finding_message": row[1] or ""},
        )

    def _first_run_chunk_payload(
        self, run_id: str, chunk_ids: list[str]
    ) -> dict[str, Any]:
        if not run_id or not chunk_ids:
            return {}
        with get_connection(self._db_path) as conn:
            att_row = conn.execute(
                """
                SELECT evidence_store_path
                FROM research_attempts
                WHERE research_run_id = ? AND status = 'completed'
                  AND evidence_store_path IS NOT NULL
                ORDER BY attempt_number DESC
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
        if not att_row or not att_row[0]:
            return {}
        try:
            ev_conn = sqlite3.connect(att_row[0])
            ev_conn.row_factory = sqlite3.Row
            chunk_row = ev_conn.execute(
                "SELECT * FROM evidence_chunks WHERE chunk_id = ?",
                (chunk_ids[0],),
            ).fetchone()
            if chunk_row is None:
                ev_conn.close()
                return {}
            document_id = str(_row_value(chunk_row, "document_id") or "")
            document_row = ev_conn.execute(
                "SELECT * FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            chunk_metadata = _json_load(_row_value(chunk_row, "metadata_json"), {})
            document_metadata = (
                _json_load(_row_value(document_row, "metadata_json"), {})
                if document_row
                else {}
            )
            payload = {
                "chunk_id": _row_value(chunk_row, "chunk_id"),
                "document_id": document_id or None,
                "text": str(_row_value(chunk_row, "text") or "")[:1000],
                "metadata": chunk_metadata,
                "document": document_metadata,
                "source_title": (
                    str(_row_value(document_row, "title"))
                    if document_row and _row_value(document_row, "title")
                    else None
                ),
                "source_type": (
                    str(_row_value(document_row, "source_family"))
                    if document_row and _row_value(document_row, "source_family")
                    else None
                ),
            }
            ev_conn.close()
            return payload
        except sqlite3.Error:
            return {}

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _unresolved(target: EvidenceResolveTarget, error_code: str) -> EvidenceResolveView:
        return EvidenceResolveView(
            target=target, resolved=False, error_code=error_code,
        )

    @staticmethod
    def _extract_metadata(ev_row) -> dict[str, Any]:
        meta: dict[str, Any] = {}
        if ev_row is None:
            return meta
        keys = ev_row.keys()
        raw_metadata = _row_value(ev_row, "metadata") if "metadata" in keys else None
        if raw_metadata:
            if isinstance(raw_metadata, str):
                loaded = _json_load(raw_metadata, {})
                if isinstance(loaded, dict):
                    meta.update(loaded)
            elif isinstance(raw_metadata, dict):
                meta.update(raw_metadata)
        for k in ("title", "source_url", "coverage_ids", "document_id", "origin", "source_family"):
            if k in keys and ev_row[k] not in (None, ""):
                meta[k] = ev_row[k]
        return meta

    @staticmethod
    def _chunk_document_metadata(conn: sqlite3.Connection, chunk_id: str) -> dict[str, Any]:
        try:
            chunk_row = conn.execute(
                "SELECT document_id, metadata_json FROM evidence_chunks WHERE chunk_id = ?",
                (chunk_id,),
            ).fetchone()
        except sqlite3.Error:
            return {}
        if chunk_row is None:
            return {}
        metadata = _json_load(_row_value(chunk_row, "metadata_json"), {})
        document_id = _row_value(chunk_row, "document_id")
        metadata["document_id"] = document_id
        try:
            document_row = conn.execute(
                "SELECT title, source_family, metadata_json FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        except sqlite3.Error:
            return metadata
        if document_row:
            metadata["document"] = _json_load(_row_value(document_row, "metadata_json"), {})
            metadata["document_title"] = _row_value(document_row, "title")
            metadata["document_source_family"] = _row_value(document_row, "source_family")
        return metadata


def _json_load(raw: Any, default: dict[str, Any]) -> dict[str, Any]:
    if not raw:
        return default
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, dict) else default


def _json_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(item) for item in raw if item is not None and str(item)]
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if item is not None and str(item)]


def _json_list_of_dicts(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _source_ref_value(
    source_refs: list[dict[str, Any]], *keys: str
) -> str | None:
    for source_ref in source_refs:
        for key in keys:
            value = source_ref.get(key)
            if value:
                return str(value)
    return None
