"""Run-scoped retrieval adapter for report_review follow-up contexts."""

from __future__ import annotations

import logging
import re
import sqlite3

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.report_review.domain.errors import (
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.report_review.domain.models import (
    CompositeEvidenceEntry,
    FollowupScope,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSourceRepository,
)

logger = logging.getLogger(__name__)


def _row_get(row: sqlite3.Row, key: str, default=None):
    return row[key] if key in row.keys() else default


def _metadata_value(row: sqlite3.Row, key: str, default: str = "") -> str:
    metadata_raw = _row_get(row, "metadata")
    if not metadata_raw:
        return default
    try:
        import json

        metadata = json.loads(metadata_raw)
    except (TypeError, ValueError):
        return default
    value = metadata.get(key, default)
    return str(value or default)


def _query_has_search_terms(query: str) -> bool:
    return bool(re.search(r"[A-Za-z0-9]{2,}", query))


class RunScopedRetrievalAdapter:
    def __init__(self, db_path=None):
        self._db_path = db_path
        self._rv_repo = ReportVersionRepository(db_path)
        self._rv_source_repo = ReportVersionSourceRepository(db_path)
        self._attempt_repo = ResearchAttemptRepository(db_path)
        self._source_repo = WorkspaceSourceRepository(db_path)

    def retrieve_evidence(
        self,
        scope: FollowupScope,
        query: str,
        max_results: int = 10,
    ) -> list[CompositeEvidenceEntry]:
        report_version_id = scope.report_version_id
        return self.retrieve_by_report_version(
            report_version_id=report_version_id,
            query=query,
            top_k=max_results,
        )

    def retrieve_by_report_version(
        self,
        *,
        report_version_id: str,
        query: str,
        top_k: int = 10,
    ) -> list[CompositeEvidenceEntry]:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        sources = self._rv_source_repo.list_by_report_version(report_version_id)
        workspace_source_id = self._default_workspace_source_id(rv.workspace_id)
        source_pairs: dict[str, str] = {}
        for src in sources:
            if not src.include_evidence:
                continue
            if src.research_run_id not in source_pairs:
                source_pairs[src.research_run_id] = src.attempt_id

        results: list[CompositeEvidenceEntry] = []

        for research_run_id, attempt_id in source_pairs.items():
            attempt = self._attempt_repo.get(attempt_id)
            if attempt is None:
                continue

            evidence_db_path = attempt.evidence_store_path
            if not evidence_db_path:
                continue

            try:
                conn = sqlite3.connect(evidence_db_path)
                conn.row_factory = sqlite3.Row
                evidence_rows = self._search_evidence(conn, query, top_k)
                conn.close()
            except Exception:
                logger.warning(
                    "Failed to search evidence db %s for run %s",
                    evidence_db_path,
                    research_run_id,
                    exc_info=True,
                )
                continue

            for row in evidence_rows:
                evidence_id = str(row["id"])
                chunk_id = str(
                    _metadata_value(row, "chunk_id")
                    or _row_get(row, "chunk_id", "")
                    or f"evidence:{evidence_id}"
                )
                document_id = str(
                    _metadata_value(row, "document_id")
                    or _row_get(row, "document_id", "")
                    or _row_get(row, "source_url", "")
                    or f"report:{report_version_id}"
                )
                entry = CompositeEvidenceEntry(
                    evidence_id=evidence_id,
                    source_run_id=research_run_id,
                    attempt_id=attempt_id,
                    chunk_id=chunk_id,
                    document_id=document_id,
                    text_snapshot=str(
                        _row_get(row, "chunk_text")
                        or _row_get(row, "summary")
                        or ""
                    )[:500],
                    workspace_source_id=(
                        _metadata_value(row, "workspace_source_id")
                        or workspace_source_id
                    ),
                    global_evidence_ref=(
                        f"evref://{research_run_id}/{attempt_id}/{evidence_id}"
                    ),
                    score=float(
                        _row_get(row, "score")
                        or _row_get(row, "relevance_score")
                        or 0.0
                    ),
                    citation_index=None,
                    coverage_item_keys=[],
                )
                results.append(entry)

        results.sort(key=lambda e: e.score, reverse=True)
        return results[:top_k]

    def _default_workspace_source_id(self, workspace_id: str) -> str:
        sources = self._source_repo.list_for_workspace(workspace_id)
        for source in sources:
            if (
                source.get("business_status") == "active"
                and source.get("ingestion_status") == "ready"
            ):
                return str(source["workspace_source_id"])
        for source in sources:
            if source.get("business_status") == "active":
                return str(source["workspace_source_id"])
        return ""

    @staticmethod
    def _search_evidence(
        conn: sqlite3.Connection,
        query: str,
        top_k: int,
    ) -> list[sqlite3.Row]:
        has_fts = False
        try:
            fts_check = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='evidence_chunks_fts'"
            ).fetchone()
            has_fts = fts_check is not None
        except Exception:
            has_fts = False

        if has_fts and query.strip():
            fts_tokens = re.findall(r"[A-Za-z0-9_]{2,}", query)
            if fts_tokens:
                fts_query = " OR ".join(
                    f'"{t}"' for t in fts_tokens[:20]
                )
                try:
                    rows = conn.execute(
                        """
                        SELECT e.*, COALESCE(e.score, e.relevance_score, 0.0) AS score
                        FROM evidence e
                        WHERE e.chunk_text LIKE ? OR e.title LIKE ? OR e.summary LIKE ?
                        ORDER BY e.selected_for_writer DESC,
                                 e.used_count DESC,
                                 COALESCE(e.relevance_score, e.score, 0.0) DESC,
                                 e.id ASC
                        LIMIT ?
                        """,
                        (
                            f"%{fts_tokens[0]}%",
                            f"%{fts_tokens[0]}%",
                            f"%{fts_tokens[0]}%",
                            top_k,
                        ),
                    ).fetchall()
                    if rows:
                        return list(rows)
                except Exception:
                    logger.debug(
                        "FTS5 search failed, falling back to LIKE",
                        exc_info=True,
                    )

        if _query_has_search_terms(query):
            like_terms = re.findall(r"[A-Za-z0-9_]{2,}", query)
            if like_terms:
                clauses = []
                params = []
                for term in like_terms[:8]:
                    clauses.append("(chunk_text LIKE ? OR title LIKE ? OR summary LIKE ?)")
                    like = f"%{term}%"
                    params.extend([like, like, like])
                rows = conn.execute(
                    f"""
                    SELECT *, COALESCE(score, relevance_score, 0.0) AS score
                    FROM evidence
                    WHERE {" OR ".join(clauses)}
                    ORDER BY selected_for_writer DESC,
                             used_count DESC,
                             COALESCE(relevance_score, score, 0.0) DESC,
                             id ASC
                    LIMIT ?
                    """,
                    (*params, top_k),
                ).fetchall()
                if rows:
                    return list(rows)

        rows = conn.execute(
            """
            SELECT *, COALESCE(score, relevance_score, 0.0) AS score
            FROM evidence
            WHERE selected_for_writer = 1 OR used_count > 0 OR evidence_quality = 'high'
            ORDER BY selected_for_writer DESC,
                     used_count DESC,
                     COALESCE(relevance_score, score, 0.0) DESC,
                     id ASC
            LIMIT ?
            """,
            (top_k,),
        ).fetchall()
        return list(rows)

    def expand_scope_to_latest(
        self,
        scope: FollowupScope,
    ) -> FollowupScope:
        return scope
