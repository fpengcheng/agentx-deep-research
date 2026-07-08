"""Build repair merge summaries for parent/child research runs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.models import (
    RepairMergeSummary,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    RepairMergeSummaryRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


class RepairMergeService:
    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = RepairMergeSummaryRepository(db_path)

    def rebuild_for_parent_run(
        self,
        *,
        workspace_id: str,
        parent_run_id: str,
    ) -> list[RepairMergeSummary]:
        relations = self._child_relations(workspace_id, parent_run_id)
        return [self._repo.upsert(self._build_summary(row)) for row in relations]

    def rebuild_for_child_run(
        self,
        *,
        workspace_id: str,
        child_run_id: str,
    ) -> RepairMergeSummary | None:
        relation = self._child_relation(workspace_id, child_run_id)
        if relation is None:
            return None
        return self._repo.upsert(self._build_summary(relation))

    def _child_relation(
        self,
        workspace_id: str,
        child_run_id: str,
    ) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT rel.*, parent.workspace_id, child.status AS child_status,
                          child.completed_at AS child_completed_at
                   FROM research_run_relations rel
                   JOIN research_runs parent
                     ON parent.research_run_id = rel.parent_run_id
                   JOIN research_runs child
                     ON child.research_run_id = rel.child_run_id
                   WHERE parent.workspace_id = ? AND rel.child_run_id = ?
                   LIMIT 1""",
                (workspace_id, child_run_id),
            ).fetchone()
        return dict(row) if row else None

    def _child_relations(
        self,
        workspace_id: str,
        parent_run_id: str,
    ) -> list[dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT rel.*, parent.workspace_id, child.status AS child_status,
                          child.completed_at AS child_completed_at
                   FROM research_run_relations rel
                   JOIN research_runs parent
                     ON parent.research_run_id = rel.parent_run_id
                   JOIN research_runs child
                     ON child.research_run_id = rel.child_run_id
                   WHERE parent.workspace_id = ? AND rel.parent_run_id = ?
                   ORDER BY rel.created_at DESC""",
                (workspace_id, parent_run_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def _build_summary(self, relation: dict[str, Any]) -> RepairMergeSummary:
        now = datetime.now(UTC)
        parent_run_id = str(relation["parent_run_id"])
        child_run_id = str(relation["child_run_id"])
        workspace_id = str(relation["workspace_id"])
        parent_counts = self._run_counts(parent_run_id)
        child_counts = self._run_counts(child_run_id)
        warnings: list[str] = []
        child_status = str(relation["child_status"])
        if child_status not in {"completed", "failed", "canceled"}:
            warnings.append("child_run_not_terminal")
        source_delta = self._delta("source_count", parent_counts, child_counts)
        evidence_delta = self._delta("evidence_count", parent_counts, child_counts)
        coverage_delta = self._delta("coverage_count", parent_counts, child_counts)
        claim_delta = self._delta("claim_count", parent_counts, child_counts)
        citation_delta = self._delta("citation_count", parent_counts, child_counts)
        report_staleness_status = self._report_staleness_status(
            parent_run_id=parent_run_id,
            child_completed_at=relation.get("child_completed_at"),
            child_status=child_status,
        )
        verifier_rerun_recommended = (
            child_status == "completed"
            and any(
                int(delta.get("delta") or 0) != 0
                for delta in (
                    source_delta,
                    evidence_delta,
                    coverage_delta,
                    claim_delta,
                    citation_delta,
                )
            )
        )
        return RepairMergeSummary(
            repair_summary_id=uuid7_str(),
            workspace_id=workspace_id,
            root_run_id=str(relation["root_run_id"]),
            parent_run_id=parent_run_id,
            child_run_id=child_run_id,
            relation_type=str(relation["relation_type"]),
            target_coverage_ids=self._load_list(
                relation.get("target_coverage_ids_json")
            ),
            source_task_ids=self._load_list(relation.get("source_task_ids_json")),
            repair_reason=relation.get("rerun_reason"),
            child_status=child_status,
            source_delta=source_delta,
            evidence_delta=evidence_delta,
            coverage_delta=coverage_delta,
            claim_delta=claim_delta,
            citation_delta=citation_delta,
            report_staleness_status=report_staleness_status,
            verifier_rerun_recommended=verifier_rerun_recommended,
            warnings=warnings,
            created_at=now,
            updated_at=now,
        )

    def _run_counts(self, run_id: str) -> dict[str, int]:
        counts = {
            "source_count": self._app_table_count(
                "research_run_sources",
                "research_run_id",
                run_id,
            ),
            "coverage_count": self._artifact_item_count(run_id, "coverage_trace"),
            "citation_count": 0,
            "claim_count": 0,
            "evidence_count": 0,
        }
        evidence_path = self._latest_evidence_store_path(run_id)
        if evidence_path:
            counts.update(self._evidence_db_counts(evidence_path))
        return counts

    def _app_table_count(self, table: str, column: str, value: str) -> int:
        with get_connection(self._db_path) as conn:
            if not self._table_exists(conn, table):
                return 0
            row = conn.execute(
                f"SELECT COUNT(*) AS count FROM {table} WHERE {column} = ?",
                (value,),
            ).fetchone()
        return int(row["count"] or 0) if row else 0

    def _artifact_item_count(self, run_id: str, artifact_type: str) -> int:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json
                   FROM research_run_artifacts
                   WHERE research_run_id = ? AND artifact_type = ?
                   ORDER BY created_at DESC LIMIT 1""",
                (run_id, artifact_type),
            ).fetchone()
        if row is None:
            return 0
        try:
            payload = json.loads(row["content_json"] or "{}")
        except json.JSONDecodeError:
            return 0
        items = payload.get("items") if isinstance(payload, dict) else None
        return len(items) if isinstance(items, list) else 0

    def _latest_evidence_store_path(self, run_id: str) -> str | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT evidence_store_path
                   FROM research_attempts
                   WHERE research_run_id = ?
                   ORDER BY attempt_number DESC LIMIT 1""",
                (run_id,),
            ).fetchone()
        if row is None or not row["evidence_store_path"]:
            return None
        return str(row["evidence_store_path"])

    def _evidence_db_counts(self, evidence_path: str) -> dict[str, int]:
        result = {"evidence_count": 0, "claim_count": 0, "citation_count": 0}
        try:
            with sqlite3.connect(evidence_path) as conn:
                for table, key in (
                    ("evidence", "evidence_count"),
                    ("claims", "claim_count"),
                ):
                    if self._table_exists(conn, table):
                        row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                        result[key] = int(row[0] or 0) if row else 0
                if self._table_exists(conn, "citation_bindings"):
                    row = conn.execute("SELECT COUNT(*) FROM citation_bindings").fetchone()
                    result["citation_count"] = int(row[0] or 0) if row else 0
        except sqlite3.Error:
            return result
        return result

    def _report_staleness_status(
        self,
        *,
        parent_run_id: str,
        child_completed_at: str | None,
        child_status: str,
    ) -> str:
        if child_status != "completed" or not child_completed_at:
            return "child_not_completed"
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT MAX(completed_at) AS latest_report_completed_at
                   FROM report_versions
                   WHERE root_run_id = ? AND status = 'completed'""",
                (parent_run_id,),
            ).fetchone()
        latest = row["latest_report_completed_at"] if row else None
        if not latest:
            return "no_completed_report"
        return "stale_after_child" if latest < child_completed_at else "current"

    @staticmethod
    def _delta(
        key: str,
        parent_counts: dict[str, int],
        child_counts: dict[str, int],
    ) -> dict[str, int]:
        parent = int(parent_counts.get(key) or 0)
        child = int(child_counts.get(key) or 0)
        return {"parent": parent, "child": child, "delta": child - parent}

    @staticmethod
    def _load_list(value: Any) -> list[str]:
        if not value:
            return []
        try:
            loaded = json.loads(str(value))
        except json.JSONDecodeError:
            return []
        return [str(item) for item in loaded] if isinstance(loaded, list) else []

    @staticmethod
    def _table_exists(conn, table_name: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
            (table_name,),
        ).fetchone()
        return row is not None
