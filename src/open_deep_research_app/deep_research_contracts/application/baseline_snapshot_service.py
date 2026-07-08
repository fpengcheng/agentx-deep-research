"""Build report baseline snapshots from app DB and AgentX artifacts."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.enums import (
    BaselineSnapshotStatus,
)
from open_deep_research_app.deep_research_contracts.domain.models import (
    ReportBaselineSnapshot,
)
from open_deep_research_app.deep_research_contracts.infrastructure.artifact_reader import (
    read_first_json,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    ReportBaselineSnapshotRepository,
    ResearchArtifactContractRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


def _load_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}
    except json.JSONDecodeError:
        return {}


def _load_list(value: str | None) -> list:
    if not value:
        return []
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, list) else []
    except json.JSONDecodeError:
        return []


class BaselineSnapshotService:
    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = ReportBaselineSnapshotRepository(db_path)
        self._contract_repo = ResearchArtifactContractRepository(db_path)

    def build_for_report(self, report_version_id: str) -> ReportBaselineSnapshot | None:
        report = self._report(report_version_id)
        if report is None:
            return None

        sources = self._report_sources(report_version_id)
        primary_source = sources[0] if sources else None
        attempt = (
            self._attempt(primary_source["attempt_id"])
            if primary_source is not None
            else self._latest_attempt(report["root_run_id"])
        )
        trace_dir = attempt.get("trace_dir") if attempt else None
        artifact_dir = attempt.get("artifact_dir") if attempt else None
        warnings: list[str] = []

        canonical_config = read_first_json(
            filename="canonical_effective_config.json",
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        ) or {}
        run_manifest = read_first_json(
            filename="run_manifest.json",
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        ) or {}
        if not canonical_config:
            embedded = run_manifest.get("canonical_effective_config")
            canonical_config = embedded if isinstance(embedded, dict) else {}
        resolved_model_matrix_payload = read_first_json(
            filename="resolved_model_matrix.json",
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        ) or {}
        resolved_model_matrix = resolved_model_matrix_payload.get(
            "resolved_model_matrix",
            resolved_model_matrix_payload,
        )
        if not isinstance(resolved_model_matrix, dict):
            resolved_model_matrix = {}

        run_source_ids = self._run_source_ids(report["root_run_id"])
        candidate_source_ids = self._candidate_source_ids(report["root_run_id"])
        evidence_store_counts = self._evidence_store_counts(
            Path(attempt["evidence_store_path"])
            if attempt and attempt.get("evidence_store_path")
            else None
        )
        coverage_summary, coverage_item_ids = self._coverage_summary(report_version_id)
        citation_summary, citation_keys = self._citation_summary(report_version_id)
        verifier_summary, audit_keys = self._verifier_summary(report_version_id)
        artifact_contract = self._contract_summary(
            workspace_id=report["workspace_id"],
            report_version_id=report_version_id,
            root_run_id=report["root_run_id"],
        )

        if not sources:
            warnings.append("report_version_sources_missing")
        if not run_source_ids:
            warnings.append("run_sources_missing_or_not_synced")
        if not candidate_source_ids:
            warnings.append("candidate_sources_missing_or_not_synced")
        if not citation_keys:
            warnings.append("citation_map_empty_or_missing")
        if not coverage_item_ids:
            warnings.append("coverage_items_empty_or_missing")
        if not artifact_contract:
            warnings.append("artifact_contract_missing")
        if evidence_store_counts.get("status") != "present":
            warnings.append(str(evidence_store_counts.get("warning") or "evidence_store_missing"))

        baseline_status = BaselineSnapshotStatus.complete
        if warnings:
            baseline_status = BaselineSnapshotStatus.partial
        if len(warnings) >= 4:
            baseline_status = BaselineSnapshotStatus.incomplete

        now = datetime.now(UTC)
        snapshot = ReportBaselineSnapshot(
            baseline_snapshot_id=uuid7_str(),
            workspace_id=report["workspace_id"],
            report_version_id=report_version_id,
            root_run_id=report["root_run_id"],
            source_set_checksum=report["source_set_checksum"],
            baseline_status=baseline_status,
            baseline_schema_version="1.0",
            canonical_effective_config=canonical_config,
            resolved_model_matrix=resolved_model_matrix,
            source_summary={
                "report_source_count": len(sources),
                "run_source_count": len(run_source_ids),
                "candidate_source_count": len(candidate_source_ids),
            },
            evidence_summary=evidence_store_counts,
            claim_summary={
                "claim_count": evidence_store_counts.get("claim_count", 0),
                "claim_support_count": evidence_store_counts.get(
                    "claim_support_count", 0
                ),
            },
            citation_summary=citation_summary,
            coverage_summary=coverage_summary,
            verifier_summary=verifier_summary,
            artifact_contract=artifact_contract,
            run_source_ids=run_source_ids,
            candidate_source_ids=candidate_source_ids,
            document_ids=evidence_store_counts.get("document_ids", []),
            chunk_ids=evidence_store_counts.get("chunk_ids", []),
            claim_ids=evidence_store_counts.get("claim_ids", []),
            citation_keys=citation_keys,
            coverage_item_ids=coverage_item_ids,
            audit_artifact_keys=audit_keys,
            warnings=warnings,
            created_at=now,
            updated_at=now,
        )
        return self._repo.upsert(snapshot)

    def _report(self, report_version_id: str) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM report_versions WHERE report_version_id = ?",
                (report_version_id,),
            ).fetchone()
        return dict(row) if row else None

    def _report_sources(self, report_version_id: str) -> list[dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_version_sources
                   WHERE report_version_id = ?
                   ORDER BY selection_order ASC""",
                (report_version_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _attempt(self, attempt_id: str | None) -> dict[str, Any] | None:
        if not attempt_id:
            return None
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM research_attempts WHERE attempt_id = ?",
                (attempt_id,),
            ).fetchone()
        return dict(row) if row else None

    def _latest_attempt(self, research_run_id: str) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_attempts
                   WHERE research_run_id = ?
                   ORDER BY attempt_number DESC LIMIT 1""",
                (research_run_id,),
            ).fetchone()
        return dict(row) if row else None

    def _run_source_ids(self, research_run_id: str) -> list[str]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT run_source_id FROM research_run_sources
                   WHERE research_run_id = ?
                   ORDER BY citation_count DESC, run_source_id ASC""",
                (research_run_id,),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def _candidate_source_ids(self, research_run_id: str) -> list[str]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT candidate_source_id FROM research_candidate_sources
                   WHERE research_run_id = ?
                   ORDER BY discovered_at ASC""",
                (research_run_id,),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def _coverage_summary(
        self, report_version_id: str
    ) -> tuple[dict[str, Any], list[str]]:
        payload = self._report_artifact_json(report_version_id, "composite_coverage")
        if not payload:
            return {"total": 0}, []
        summary = payload.get("coverage_summary")
        items = payload.get("items")
        coverage_ids = []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                coverage_id = item.get("coverage_item_id") or item.get("coverage_id")
                if coverage_id:
                    coverage_ids.append(str(coverage_id))
        return (summary if isinstance(summary, dict) else {"total": len(coverage_ids)}), coverage_ids

    def _citation_summary(
        self, report_version_id: str
    ) -> tuple[dict[str, Any], list[str]]:
        payload = self._report_artifact_json(report_version_id, "citation_map")
        if not payload:
            return {"citation_count": 0}, []
        citations = payload.get("citations")
        citation_keys = []
        if isinstance(citations, list):
            for index, citation in enumerate(citations, start=1):
                if isinstance(citation, dict):
                    citation_keys.append(
                        str(
                            citation.get("citation_key")
                            or citation.get("id")
                            or citation.get("marker")
                            or index
                        )
                    )
        return {
            "citation_count": int(payload.get("citation_count") or len(citation_keys)),
            "parent_citation_count": int(payload.get("parent_citation_count") or 0),
            "child_citation_count": int(payload.get("child_citation_count") or 0),
        }, citation_keys

    def _verifier_summary(
        self, report_version_id: str
    ) -> tuple[dict[str, Any], list[str]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT verification_run_id, status, verifier_mode, summary_json
                   FROM verification_runs
                   WHERE report_version_id = ?
                   ORDER BY created_at DESC""",
                (report_version_id,),
            ).fetchall()
        modes = [str(row["verifier_mode"]) for row in rows]
        summaries = [_load_dict(row["summary_json"]) for row in rows]
        return {
            "verification_run_count": len(rows),
            "modes": modes,
            "summaries": summaries,
        }, modes

    def _report_artifact_json(
        self, report_version_id: str, artifact_type: str
    ) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = ?
                   ORDER BY created_at DESC LIMIT 1""",
                (report_version_id, artifact_type),
            ).fetchone()
        return _load_dict(row[0]) if row else {}

    def _contract_summary(
        self, *, workspace_id: str, report_version_id: str, root_run_id: str
    ) -> dict[str, Any]:
        contract = self._contract_repo.get_latest_for_report(
            workspace_id, report_version_id
        ) or self._contract_repo.get_latest_for_run(workspace_id, root_run_id)
        if contract is None:
            return {}
        return {
            "artifact_contract_id": contract.artifact_contract_id,
            "status": contract.status.value,
            "depth": contract.depth,
            "rag_profile": contract.rag_profile,
            "red_blue_mode": contract.red_blue_mode,
            "warnings": contract.warnings,
            "failures": contract.failures,
        }

    def _evidence_store_counts(self, path: Path | None) -> dict[str, Any]:
        if path is None or not path.exists():
            return {"status": "missing", "warning": "evidence_store_missing"}
        try:
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            try:
                tables = {
                    str(row[0])
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                document_ids = self._ids(conn, "documents", "document_id", tables)
                chunk_ids = self._ids(conn, "evidence_chunks", "chunk_id", tables)
                claim_ids = self._ids(conn, "claims", "claim_id", tables)
                claim_support_count = self._count(conn, "claim_support", tables)
                return {
                    "status": "present",
                    "document_count": len(document_ids),
                    "chunk_count": len(chunk_ids),
                    "claim_count": len(claim_ids),
                    "claim_support_count": claim_support_count,
                    "document_ids": document_ids,
                    "chunk_ids": chunk_ids,
                    "claim_ids": claim_ids,
                }
            finally:
                conn.close()
        except Exception as exc:
            return {
                "status": "unreadable",
                "warning": "evidence_store_unreadable",
                "error": str(exc),
            }

    @staticmethod
    def _ids(
        conn: sqlite3.Connection,
        table: str,
        column: str,
        tables: set[str],
        *,
        limit: int = 500,
    ) -> list[str]:
        if table not in tables:
            return []
        try:
            rows = conn.execute(
                f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL LIMIT ?",
                (limit,),
            ).fetchall()
            return [str(row[0]) for row in rows]
        except sqlite3.Error:
            return []

    @staticmethod
    def _count(conn: sqlite3.Connection, table: str, tables: set[str]) -> int:
        if table not in tables:
            return 0
        try:
            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            return int(row[0] or 0) if row else 0
        except sqlite3.Error:
            return 0

