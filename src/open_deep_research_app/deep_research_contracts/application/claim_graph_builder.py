"""Build report-level claim/evidence graph rows from AgentX artifacts."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.models import (
    ReportClaimGraphItem,
)
from open_deep_research_app.deep_research_contracts.infrastructure.artifact_reader import (
    read_first_json,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    ReportClaimGraphRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


def _load_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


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


class ClaimGraphBuilder:
    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = ReportClaimGraphRepository(db_path)

    def build_for_report(self, report_version_id: str) -> list[ReportClaimGraphItem]:
        report = self._report(report_version_id)
        if report is None:
            return []
        attempt = self._preferred_attempt(report_version_id, report["root_run_id"])
        trace_dir = attempt.get("trace_dir") if attempt else None
        evidence_path = Path(attempt["evidence_store_path"]) if attempt and attempt.get("evidence_store_path") else None
        run_source_by_document = self._run_source_by_document(report["root_run_id"])

        items = self._items_from_evidence_db(
            report=report,
            evidence_path=evidence_path,
            run_source_by_document=run_source_by_document,
        )
        if not items:
            items = self._items_from_claim_bindings(
                report=report,
                trace_dir=trace_dir,
                run_source_by_document=run_source_by_document,
            )
        if not items:
            items = self._items_from_claim_outline(
                report=report,
                trace_dir=trace_dir,
                run_source_by_document=run_source_by_document,
            )
        if not items:
            items = [self._unresolved_item(report, "claim graph source artifacts missing")]
        return self._repo.replace_for_report(report_version_id, items)

    def _items_from_evidence_db(
        self,
        *,
        report: dict[str, Any],
        evidence_path: Path | None,
        run_source_by_document: dict[str, str],
    ) -> list[ReportClaimGraphItem]:
        if evidence_path is None or not evidence_path.exists():
            return []
        conn = sqlite3.connect(evidence_path)
        conn.row_factory = sqlite3.Row
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if "claims" not in tables:
                return []
            claims = [dict(row) for row in conn.execute("SELECT * FROM claims")]
            supports = (
                [dict(row) for row in conn.execute("SELECT * FROM claim_support")]
                if "claim_support" in tables
                else []
            )
            chunks = (
                {
                    str(row["chunk_id"]): dict(row)
                    for row in conn.execute("SELECT * FROM evidence_chunks")
                }
                if "evidence_chunks" in tables
                else {}
            )
            documents = (
                {
                    str(row["document_id"]): dict(row)
                    for row in conn.execute("SELECT * FROM documents")
                }
                if "documents" in tables
                else {}
            )
        finally:
            conn.close()

        supports_by_claim: dict[str, list[dict[str, Any]]] = {}
        for support in supports:
            supports_by_claim.setdefault(str(support.get("claim_id")), []).append(support)

        now = datetime.now(UTC)
        items: list[ReportClaimGraphItem] = []
        for claim in claims:
            metadata = _load_dict(claim.get("metadata_json"))
            claim_supports = supports_by_claim.get(str(claim.get("claim_id")), [])
            classified = self._classify_supports(claim_supports)
            chunk_ids = _unique([support.get("chunk_id") for support in claim_supports])
            source_refs = self._source_refs_for_chunks(
                chunk_ids=chunk_ids,
                chunks=chunks,
                documents=documents,
                run_source_by_document=run_source_by_document,
            )
            document_ids = _unique([ref.get("document_id") for ref in source_refs])
            run_source_ids = _unique(
                [run_source_by_document.get(document_id) for document_id in document_ids]
            )
            items.append(
                ReportClaimGraphItem(
                    graph_item_id=uuid7_str(),
                    workspace_id=report["workspace_id"],
                    report_version_id=report["report_version_id"],
                    root_run_id=report["root_run_id"],
                    claim_id=str(claim.get("claim_id")),
                    claim_text=str(claim.get("claim_text") or ""),
                    claim_kind=claim.get("claim_type"),
                    report_section_id=claim.get("section_id"),
                    report_section_title=claim.get("section_id"),
                    report_anchor=claim.get("section_id"),
                    coverage_ids=_unique(_as_list(metadata.get("coverage_ids"))),
                    task_ids=[],
                    citation_keys=_unique(_as_list(metadata.get("citation_markers"))),
                    supporting_chunk_ids=classified["supporting"],
                    contradicting_chunk_ids=classified["contradicting"],
                    insufficient_chunk_ids=classified["insufficient"],
                    supporting_run_source_ids=run_source_ids,
                    contradicting_run_source_ids=[],
                    source_refs=source_refs,
                    support_status=classified["support_status"],
                    support_score=classified["support_score"],
                    verifier_status="verified" if claim_supports else "not_verified",
                    verifier_mode="red_blue" if claim_supports else None,
                    risk_level=claim.get("risk_level") or metadata.get("risk_level"),
                    confidence=metadata.get("confidence"),
                    resolution_status="canonical" if claim_supports else "unresolved",
                    resolution_source="evidence_db",
                    metadata={
                        "claim_metadata": metadata,
                        "support_count": len(claim_supports),
                    },
                    created_at=now,
                    updated_at=now,
                )
            )
        return items

    def _items_from_claim_bindings(
        self,
        *,
        report: dict[str, Any],
        trace_dir: str | Path | None,
        run_source_by_document: dict[str, str],
    ) -> list[ReportClaimGraphItem]:
        payload = read_first_json(
            filename="claim_evidence_bindings.json",
            trace_dir=trace_dir,
            artifact_dir=None,
        )
        rows = payload if isinstance(payload, list) else []
        now = datetime.now(UTC)
        items: list[ReportClaimGraphItem] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            evidence_rows = [item for item in _as_list(row.get("bound_evidence")) if isinstance(item, dict)]
            source_refs = [self._source_ref_from_binding_evidence(item, run_source_by_document) for item in evidence_rows]
            chunk_ids = _unique(
                [
                    item.get("chunk_id") or item.get("evidence_id")
                    for item in evidence_rows
                    if str(item.get("chunk_id") or item.get("evidence_id") or "").startswith("DOC_")
                ]
            )
            status = str(row.get("status") or "").lower()
            items.append(
                ReportClaimGraphItem(
                    graph_item_id=uuid7_str(),
                    workspace_id=report["workspace_id"],
                    report_version_id=report["report_version_id"],
                    root_run_id=report["root_run_id"],
                    claim_id=str(row.get("claim_id") or f"claim:{len(items) + 1}"),
                    claim_text=str(row.get("claim_text") or ""),
                    claim_kind=None,
                    report_section_id=None,
                    report_section_title=None,
                    report_anchor=None,
                    coverage_ids=[],
                    task_ids=[],
                    citation_keys=[],
                    supporting_chunk_ids=chunk_ids,
                    contradicting_chunk_ids=[],
                    insufficient_chunk_ids=[],
                    supporting_run_source_ids=_unique([ref.get("run_source_id") for ref in source_refs]),
                    contradicting_run_source_ids=[],
                    source_refs=source_refs,
                    support_status="supported" if status == "bound" else "unresolved",
                    support_score=None,
                    verifier_status="not_verified",
                    verifier_mode=None,
                    risk_level=None,
                    confidence=None,
                    resolution_status="artifact_fallback",
                    resolution_source="claim_evidence_bindings",
                    metadata={"binding_status": row.get("status")},
                    created_at=now,
                    updated_at=now,
                )
            )
        return items

    def _items_from_claim_outline(
        self,
        *,
        report: dict[str, Any],
        trace_dir: str | Path | None,
        run_source_by_document: dict[str, str],
    ) -> list[ReportClaimGraphItem]:
        payload = read_first_json(
            filename="claim_evidence_outline.json",
            trace_dir=trace_dir,
            artifact_dir=None,
        ) or {}
        rows = _as_list(payload.get("items")) if isinstance(payload, dict) else []
        now = datetime.now(UTC)
        items: list[ReportClaimGraphItem] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            chunk_ids = _unique(_as_list(row.get("chunk_ids")))
            document_ids = _unique([chunk_id.split("_C", 1)[0].split("_P", 1)[0] for chunk_id in chunk_ids])
            source_refs = [
                {
                    "document_id": document_id,
                    "run_source_id": run_source_by_document.get(document_id),
                }
                for document_id in document_ids
            ]
            items.append(
                ReportClaimGraphItem(
                    graph_item_id=uuid7_str(),
                    workspace_id=report["workspace_id"],
                    report_version_id=report["report_version_id"],
                    root_run_id=report["root_run_id"],
                    claim_id=str(row.get("claim_id") or f"outline:{len(items) + 1}"),
                    claim_text=str(row.get("claim_text") or ""),
                    claim_kind=None,
                    report_section_id=row.get("section_hint"),
                    report_section_title=row.get("section_hint"),
                    report_anchor=row.get("section_hint"),
                    coverage_ids=_unique(_as_list(row.get("coverage_ids"))),
                    task_ids=[],
                    citation_keys=_unique(_as_list(row.get("citation_markers"))),
                    supporting_chunk_ids=chunk_ids,
                    contradicting_chunk_ids=[],
                    insufficient_chunk_ids=[],
                    supporting_run_source_ids=_unique([ref.get("run_source_id") for ref in source_refs]),
                    contradicting_run_source_ids=[],
                    source_refs=source_refs,
                    support_status=str(row.get("action") or "unresolved"),
                    support_score=None,
                    verifier_status="not_verified",
                    verifier_mode=None,
                    risk_level=row.get("risk_level"),
                    confidence=row.get("confidence"),
                    resolution_status="artifact_fallback",
                    resolution_source="claim_evidence_outline",
                    metadata={"action": row.get("action"), "rationale": row.get("rationale")},
                    created_at=now,
                    updated_at=now,
                )
            )
        return items

    @staticmethod
    def _classify_supports(supports: list[dict[str, Any]]) -> dict[str, Any]:
        supporting: list[str] = []
        contradicting: list[str] = []
        insufficient: list[str] = []
        scores: list[float] = []
        for support in supports:
            chunk_id = str(support.get("chunk_id") or "")
            label = str(support.get("support_label") or "").lower()
            if support.get("support_score") is not None:
                scores.append(float(support["support_score"]))
            if "contradict" in label:
                contradicting.append(chunk_id)
            elif label in {"supported", "verified", "support"}:
                supporting.append(chunk_id)
            else:
                insufficient.append(chunk_id)
        if contradicting:
            status = "contradicted"
        elif supporting:
            status = "supported"
        elif insufficient:
            status = "insufficient"
        else:
            status = "unresolved"
        return {
            "supporting": _unique(supporting),
            "contradicting": _unique(contradicting),
            "insufficient": _unique(insufficient),
            "support_status": status,
            "support_score": max(scores) if scores else None,
        }

    @staticmethod
    def _source_refs_for_chunks(
        *,
        chunk_ids: list[str],
        chunks: dict[str, dict[str, Any]],
        documents: dict[str, dict[str, Any]],
        run_source_by_document: dict[str, str],
    ) -> list[dict[str, Any]]:
        refs: list[dict[str, Any]] = []
        for chunk_id in chunk_ids:
            chunk = chunks.get(chunk_id, {})
            document_id = str(chunk.get("document_id") or "")
            document = documents.get(document_id, {})
            refs.append(
                {
                    "chunk_id": chunk_id,
                    "document_id": document_id or None,
                    "run_source_id": run_source_by_document.get(document_id),
                    "title": document.get("title"),
                    "url": document.get("canonical_url") or document.get("original_url"),
                    "domain": document.get("domain"),
                    "source_family": document.get("source_family"),
                }
            )
        return refs

    @staticmethod
    def _source_ref_from_binding_evidence(
        evidence: dict[str, Any],
        run_source_by_document: dict[str, str],
    ) -> dict[str, Any]:
        document_id = str(evidence.get("document_id") or "")
        return {
            "evidence_id": evidence.get("evidence_id"),
            "document_id": document_id or None,
            "run_source_id": run_source_by_document.get(document_id),
            "title": evidence.get("title"),
            "url": evidence.get("source_url"),
            "domain": evidence.get("source_domain"),
            "source_family": evidence.get("source_family"),
        }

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
    def _unresolved_item(report: dict[str, Any], reason: str) -> ReportClaimGraphItem:
        now = datetime.now(UTC)
        return ReportClaimGraphItem(
            graph_item_id=uuid7_str(),
            workspace_id=report["workspace_id"],
            report_version_id=report["report_version_id"],
            root_run_id=report["root_run_id"],
            claim_id="unresolved:claims",
            claim_text=reason,
            claim_kind=None,
            report_section_id=None,
            report_section_title=None,
            report_anchor=None,
            coverage_ids=[],
            task_ids=[],
            citation_keys=[],
            supporting_chunk_ids=[],
            contradicting_chunk_ids=[],
            insufficient_chunk_ids=[],
            supporting_run_source_ids=[],
            contradicting_run_source_ids=[],
            source_refs=[],
            support_status="unresolved",
            support_score=None,
            verifier_status="not_verified",
            verifier_mode=None,
            risk_level=None,
            confidence=None,
            resolution_status="artifact_missing",
            resolution_source="none",
            metadata={"reason": reason},
            created_at=now,
            updated_at=now,
        )
