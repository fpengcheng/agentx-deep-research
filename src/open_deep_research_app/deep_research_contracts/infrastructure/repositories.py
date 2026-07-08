"""Repositories for AgentX deep research contracts."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.enums import (
    ArtifactContractStatus,
    BaselineSnapshotStatus,
)
from open_deep_research_app.deep_research_contracts.domain.models import (
    RepairMergeSummary,
    ReportBaselineSnapshot,
    ReportCitationGraphItem,
    ReportClaimGraphItem,
    ResearchArtifactContract,
    SourceLifecycleEvent,
)


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _load_list(value: str | None) -> list:
    if not value:
        return []
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, list) else []
    except json.JSONDecodeError:
        return []


def _load_dict(value: str | None) -> dict:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}
    except json.JSONDecodeError:
        return {}


def _row_to_contract(row: dict) -> ResearchArtifactContract:
    return ResearchArtifactContract(
        artifact_contract_id=row["artifact_contract_id"],
        workspace_id=row["workspace_id"],
        research_run_id=row["research_run_id"],
        attempt_id=row["attempt_id"],
        report_version_id=row["report_version_id"],
        depth=row["depth"],
        rag_profile=row["rag_profile"],
        red_blue_mode=row["red_blue_mode"],
        contract_version=row["contract_version"],
        status=ArtifactContractStatus(row["status"]),
        required_artifacts=_load_list(row["required_artifacts_json"]),
        optional_artifacts=_load_list(row["optional_artifacts_json"]),
        artifact_results=_load_dict(row["artifact_results_json"]),
        warnings=_load_list(row["warnings_json"]),
        failures=_load_list(row["failures_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_baseline(row: dict) -> ReportBaselineSnapshot:
    return ReportBaselineSnapshot(
        baseline_snapshot_id=row["baseline_snapshot_id"],
        workspace_id=row["workspace_id"],
        report_version_id=row["report_version_id"],
        root_run_id=row["root_run_id"],
        source_set_checksum=row["source_set_checksum"],
        baseline_status=BaselineSnapshotStatus(row["baseline_status"]),
        baseline_schema_version=row["baseline_schema_version"],
        canonical_effective_config=_load_dict(row["canonical_effective_config_json"]),
        resolved_model_matrix=_load_dict(row["resolved_model_matrix_json"]),
        source_summary=_load_dict(row["source_summary_json"]),
        evidence_summary=_load_dict(row["evidence_summary_json"]),
        claim_summary=_load_dict(row["claim_summary_json"]),
        citation_summary=_load_dict(row["citation_summary_json"]),
        coverage_summary=_load_dict(row["coverage_summary_json"]),
        verifier_summary=_load_dict(row["verifier_summary_json"]),
        artifact_contract=_load_dict(row["artifact_contract_json"]),
        run_source_ids=[str(item) for item in _load_list(row["run_source_ids_json"])],
        candidate_source_ids=[
            str(item) for item in _load_list(row["candidate_source_ids_json"])
        ],
        document_ids=[str(item) for item in _load_list(row["document_ids_json"])],
        chunk_ids=[str(item) for item in _load_list(row["chunk_ids_json"])],
        claim_ids=[str(item) for item in _load_list(row["claim_ids_json"])],
        citation_keys=[str(item) for item in _load_list(row["citation_keys_json"])],
        coverage_item_ids=[
            str(item) for item in _load_list(row["coverage_item_ids_json"])
        ],
        audit_artifact_keys=[
            str(item) for item in _load_list(row["audit_artifact_keys_json"])
        ],
        warnings=[str(item) for item in _load_list(row["warnings_json"])],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_claim_graph_item(row: dict) -> ReportClaimGraphItem:
    return ReportClaimGraphItem(
        graph_item_id=row["graph_item_id"],
        workspace_id=row["workspace_id"],
        report_version_id=row["report_version_id"],
        root_run_id=row["root_run_id"],
        claim_id=row["claim_id"],
        claim_text=row["claim_text"],
        claim_kind=row["claim_kind"],
        report_section_id=row["report_section_id"],
        report_section_title=row["report_section_title"],
        report_anchor=row["report_anchor"],
        coverage_ids=[str(item) for item in _load_list(row["coverage_ids_json"])],
        task_ids=[str(item) for item in _load_list(row["task_ids_json"])],
        citation_keys=[str(item) for item in _load_list(row["citation_keys_json"])],
        supporting_chunk_ids=[
            str(item) for item in _load_list(row["supporting_chunk_ids_json"])
        ],
        contradicting_chunk_ids=[
            str(item) for item in _load_list(row["contradicting_chunk_ids_json"])
        ],
        insufficient_chunk_ids=[
            str(item) for item in _load_list(row["insufficient_chunk_ids_json"])
        ],
        supporting_run_source_ids=[
            str(item) for item in _load_list(row["supporting_run_source_ids_json"])
        ],
        contradicting_run_source_ids=[
            str(item)
            for item in _load_list(row["contradicting_run_source_ids_json"])
        ],
        source_refs=_load_list(row["source_refs_json"]),
        support_status=row["support_status"],
        support_score=row["support_score"],
        verifier_status=row["verifier_status"],
        verifier_mode=row["verifier_mode"],
        risk_level=row["risk_level"],
        confidence=row["confidence"],
        resolution_status=row["resolution_status"],
        resolution_source=row["resolution_source"],
        metadata=_load_dict(row["metadata_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_citation_graph_item(row: dict) -> ReportCitationGraphItem:
    return ReportCitationGraphItem(
        citation_graph_item_id=row["citation_graph_item_id"],
        workspace_id=row["workspace_id"],
        report_version_id=row["report_version_id"],
        root_run_id=row["root_run_id"],
        citation_key=row["citation_key"],
        marker=row["marker"],
        report_anchor=row["report_anchor"],
        claim_ids=[str(item) for item in _load_list(row["claim_ids_json"])],
        chunk_ids=[str(item) for item in _load_list(row["chunk_ids_json"])],
        document_ids=[str(item) for item in _load_list(row["document_ids_json"])],
        run_source_ids=[str(item) for item in _load_list(row["run_source_ids_json"])],
        source_refs=_load_list(row["source_refs_json"]),
        citation_safe=bool(row["citation_safe"]),
        verified=bool(row["verified"]),
        resolution_status=row["resolution_status"],
        resolution_source=row["resolution_source"],
        metadata=_load_dict(row["metadata_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_source_lifecycle_event(row: dict) -> SourceLifecycleEvent:
    return SourceLifecycleEvent(
        event_id=row["event_id"],
        workspace_id=row["workspace_id"],
        research_run_id=row["research_run_id"],
        attempt_id=row["attempt_id"],
        candidate_source_id=row["candidate_source_id"],
        run_source_id=row["run_source_id"],
        event_stage=row["event_stage"],
        event_type=row["event_type"],
        event_status=row["event_status"],
        source_origin=row["source_origin"],
        source_family=row["source_family"],
        provider=row["provider"],
        query=row["query"],
        url=row["url"],
        canonical_url=row["canonical_url"],
        domain=row["domain"],
        title=row["title"],
        document_id=row["document_id"],
        chunk_id=row["chunk_id"],
        claim_id=row["claim_id"],
        citation_key=row["citation_key"],
        task_id=row["task_id"],
        coverage_ids=[str(item) for item in _load_list(row["coverage_ids_json"])],
        reason_code=row["reason_code"],
        message=row["message"],
        payload=_load_dict(row["payload_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_repair_merge_summary(row: dict) -> RepairMergeSummary:
    return RepairMergeSummary(
        repair_summary_id=row["repair_summary_id"],
        workspace_id=row["workspace_id"],
        root_run_id=row["root_run_id"],
        parent_run_id=row["parent_run_id"],
        child_run_id=row["child_run_id"],
        relation_type=row["relation_type"],
        target_coverage_ids=[
            str(item) for item in _load_list(row["target_coverage_ids_json"])
        ],
        source_task_ids=[
            str(item) for item in _load_list(row["source_task_ids_json"])
        ],
        repair_reason=row["repair_reason"],
        child_status=row["child_status"],
        source_delta=_load_dict(row["source_delta_json"]),
        evidence_delta=_load_dict(row["evidence_delta_json"]),
        coverage_delta=_load_dict(row["coverage_delta_json"]),
        claim_delta=_load_dict(row["claim_delta_json"]),
        citation_delta=_load_dict(row["citation_delta_json"]),
        report_staleness_status=row["report_staleness_status"],
        verifier_rerun_recommended=bool(row["verifier_rerun_recommended"]),
        warnings=[str(item) for item in _load_list(row["warnings_json"])],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


class ResearchArtifactContractRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def upsert(self, contract: ResearchArtifactContract) -> ResearchArtifactContract:
        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                """SELECT artifact_contract_id, created_at
                   FROM research_artifact_contracts
                   WHERE workspace_id = ?
                     AND research_run_id = ?
                     AND COALESCE(attempt_id, '') = COALESCE(?, '')
                     AND COALESCE(report_version_id, '') = COALESCE(?, '')
                   ORDER BY updated_at DESC LIMIT 1""",
                (
                    contract.workspace_id,
                    contract.research_run_id,
                    contract.attempt_id,
                    contract.report_version_id,
                ),
            ).fetchone()
            artifact_contract_id = (
                existing["artifact_contract_id"]
                if existing
                else contract.artifact_contract_id
            )
            created_at = existing["created_at"] if existing else contract.created_at.isoformat()
            conn.execute(
                """INSERT OR REPLACE INTO research_artifact_contracts
                   (artifact_contract_id, workspace_id, research_run_id, attempt_id,
                    report_version_id, depth, rag_profile, red_blue_mode,
                    contract_version, status, required_artifacts_json,
                    optional_artifacts_json, artifact_results_json, warnings_json,
                    failures_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    artifact_contract_id,
                    contract.workspace_id,
                    contract.research_run_id,
                    contract.attempt_id,
                    contract.report_version_id,
                    contract.depth,
                    contract.rag_profile,
                    contract.red_blue_mode,
                    contract.contract_version,
                    contract.status.value,
                    _dump(contract.required_artifacts),
                    _dump(contract.optional_artifacts),
                    _dump(contract.artifact_results),
                    _dump(contract.warnings),
                    _dump(contract.failures),
                    created_at,
                    contract.updated_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(artifact_contract_id)

    def get(self, artifact_contract_id: str) -> ResearchArtifactContract | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM research_artifact_contracts WHERE artifact_contract_id = ?",
                (artifact_contract_id,),
            ).fetchone()
        return _row_to_contract(dict(row)) if row else None

    def get_latest_for_run(
        self, workspace_id: str, research_run_id: str
    ) -> ResearchArtifactContract | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_artifact_contracts
                   WHERE workspace_id = ? AND research_run_id = ?
                   ORDER BY updated_at DESC LIMIT 1""",
                (workspace_id, research_run_id),
            ).fetchone()
        return _row_to_contract(dict(row)) if row else None

    def get_latest_for_report(
        self, workspace_id: str, report_version_id: str
    ) -> ResearchArtifactContract | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_artifact_contracts
                   WHERE workspace_id = ? AND report_version_id = ?
                   ORDER BY updated_at DESC LIMIT 1""",
                (workspace_id, report_version_id),
            ).fetchone()
        return _row_to_contract(dict(row)) if row else None


class ReportBaselineSnapshotRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def upsert(self, snapshot: ReportBaselineSnapshot) -> ReportBaselineSnapshot:
        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                """SELECT baseline_snapshot_id, created_at
                   FROM report_baseline_snapshots
                   WHERE report_version_id = ?""",
                (snapshot.report_version_id,),
            ).fetchone()
            baseline_snapshot_id = (
                existing["baseline_snapshot_id"]
                if existing
                else snapshot.baseline_snapshot_id
            )
            created_at = existing["created_at"] if existing else snapshot.created_at.isoformat()
            conn.execute(
                """INSERT OR REPLACE INTO report_baseline_snapshots
                   (baseline_snapshot_id, workspace_id, report_version_id,
                    root_run_id, source_set_checksum, baseline_status,
                    baseline_schema_version, canonical_effective_config_json,
                    resolved_model_matrix_json, source_summary_json,
                    evidence_summary_json, claim_summary_json,
                    citation_summary_json, coverage_summary_json,
                    verifier_summary_json, artifact_contract_json,
                    run_source_ids_json, candidate_source_ids_json,
                    document_ids_json, chunk_ids_json, claim_ids_json,
                    citation_keys_json, coverage_item_ids_json,
                    audit_artifact_keys_json, warnings_json, created_at,
                    updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    baseline_snapshot_id,
                    snapshot.workspace_id,
                    snapshot.report_version_id,
                    snapshot.root_run_id,
                    snapshot.source_set_checksum,
                    snapshot.baseline_status.value,
                    snapshot.baseline_schema_version,
                    _dump(snapshot.canonical_effective_config),
                    _dump(snapshot.resolved_model_matrix),
                    _dump(snapshot.source_summary),
                    _dump(snapshot.evidence_summary),
                    _dump(snapshot.claim_summary),
                    _dump(snapshot.citation_summary),
                    _dump(snapshot.coverage_summary),
                    _dump(snapshot.verifier_summary),
                    _dump(snapshot.artifact_contract),
                    _dump(snapshot.run_source_ids),
                    _dump(snapshot.candidate_source_ids),
                    _dump(snapshot.document_ids),
                    _dump(snapshot.chunk_ids),
                    _dump(snapshot.claim_ids),
                    _dump(snapshot.citation_keys),
                    _dump(snapshot.coverage_item_ids),
                    _dump(snapshot.audit_artifact_keys),
                    _dump(snapshot.warnings),
                    created_at,
                    snapshot.updated_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get_by_report(snapshot.report_version_id)

    def get_by_report(self, report_version_id: str) -> ReportBaselineSnapshot | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM report_baseline_snapshots WHERE report_version_id = ?",
                (report_version_id,),
            ).fetchone()
        return _row_to_baseline(dict(row)) if row else None


class ReportClaimGraphRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def replace_for_report(
        self,
        report_version_id: str,
        items: list[ReportClaimGraphItem],
    ) -> list[ReportClaimGraphItem]:
        with get_connection(self._db_path) as conn:
            conn.execute(
                "DELETE FROM report_claim_graph_items WHERE report_version_id = ?",
                (report_version_id,),
            )
            for item in items:
                conn.execute(
                    """INSERT INTO report_claim_graph_items
                       (graph_item_id, workspace_id, report_version_id, root_run_id,
                        claim_id, claim_text, claim_kind, report_section_id,
                        report_section_title, report_anchor, coverage_ids_json,
                        task_ids_json, citation_keys_json, supporting_chunk_ids_json,
                        contradicting_chunk_ids_json, insufficient_chunk_ids_json,
                        supporting_run_source_ids_json,
                        contradicting_run_source_ids_json, source_refs_json,
                        support_status, support_score, verifier_status, verifier_mode,
                        risk_level, confidence, resolution_status, resolution_source,
                        metadata_json, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                               ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        item.graph_item_id,
                        item.workspace_id,
                        item.report_version_id,
                        item.root_run_id,
                        item.claim_id,
                        item.claim_text,
                        item.claim_kind,
                        item.report_section_id,
                        item.report_section_title,
                        item.report_anchor,
                        _dump(item.coverage_ids),
                        _dump(item.task_ids),
                        _dump(item.citation_keys),
                        _dump(item.supporting_chunk_ids),
                        _dump(item.contradicting_chunk_ids),
                        _dump(item.insufficient_chunk_ids),
                        _dump(item.supporting_run_source_ids),
                        _dump(item.contradicting_run_source_ids),
                        _dump(item.source_refs),
                        item.support_status,
                        item.support_score,
                        item.verifier_status,
                        item.verifier_mode,
                        item.risk_level,
                        item.confidence,
                        item.resolution_status,
                        item.resolution_source,
                        _dump(item.metadata),
                        item.created_at.isoformat(),
                        item.updated_at.isoformat(),
                    ),
                )
            conn.commit()
        return self.list_by_report(report_version_id)

    def list_by_report(self, report_version_id: str) -> list[ReportClaimGraphItem]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_claim_graph_items
                   WHERE report_version_id = ?
                   ORDER BY claim_id ASC""",
                (report_version_id,),
            ).fetchall()
        return [_row_to_claim_graph_item(dict(row)) for row in rows]


class ReportCitationGraphRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def replace_for_report(
        self,
        report_version_id: str,
        items: list[ReportCitationGraphItem],
    ) -> list[ReportCitationGraphItem]:
        with get_connection(self._db_path) as conn:
            conn.execute(
                "DELETE FROM report_citation_graph_items WHERE report_version_id = ?",
                (report_version_id,),
            )
            for item in items:
                conn.execute(
                    """INSERT INTO report_citation_graph_items
                       (citation_graph_item_id, workspace_id, report_version_id,
                        root_run_id, citation_key, marker, report_anchor,
                        claim_ids_json, chunk_ids_json, document_ids_json,
                        run_source_ids_json, source_refs_json, citation_safe,
                        verified, resolution_status, resolution_source,
                        metadata_json, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        item.citation_graph_item_id,
                        item.workspace_id,
                        item.report_version_id,
                        item.root_run_id,
                        item.citation_key,
                        item.marker,
                        item.report_anchor,
                        _dump(item.claim_ids),
                        _dump(item.chunk_ids),
                        _dump(item.document_ids),
                        _dump(item.run_source_ids),
                        _dump(item.source_refs),
                        1 if item.citation_safe else 0,
                        1 if item.verified else 0,
                        item.resolution_status,
                        item.resolution_source,
                        _dump(item.metadata),
                        item.created_at.isoformat(),
                        item.updated_at.isoformat(),
                    ),
                )
            conn.commit()
        return self.list_by_report(report_version_id)

    def list_by_report(
        self,
        report_version_id: str,
    ) -> list[ReportCitationGraphItem]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_citation_graph_items
                   WHERE report_version_id = ?
                   ORDER BY citation_key ASC""",
                (report_version_id,),
            ).fetchall()
        return [_row_to_citation_graph_item(dict(row)) for row in rows]


class SourceLifecycleEventRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def append(self, event: SourceLifecycleEvent) -> SourceLifecycleEvent:
        with get_connection(self._db_path) as conn:
            self._insert(conn, event)
            conn.commit()
        return event

    def replace_for_run(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        events: list[SourceLifecycleEvent],
    ) -> list[SourceLifecycleEvent]:
        with get_connection(self._db_path) as conn:
            existing_rows = conn.execute(
                """SELECT * FROM source_lifecycle_events
                   WHERE workspace_id = ? AND research_run_id = ?""",
                (workspace_id, research_run_id),
            ).fetchall()
            preserved_events = [
                _row_to_source_lifecycle_event(dict(row))
                for row in existing_rows
                if _load_dict(row["payload_json"]).get("sync_source")
                not in {None, "read_model_rebuild"}
            ]
            conn.execute(
                """DELETE FROM source_lifecycle_events
                   WHERE workspace_id = ? AND research_run_id = ?""",
                (workspace_id, research_run_id),
            )
            for event in [*events, *preserved_events]:
                self._insert(conn, event)
            conn.commit()
        return self.list_for_run(
            workspace_id=workspace_id,
            research_run_id=research_run_id,
            limit=None,
        )

    def _insert(self, conn, event: SourceLifecycleEvent) -> None:
        conn.execute(
            """INSERT OR REPLACE INTO source_lifecycle_events
               (event_id, workspace_id, research_run_id, attempt_id,
                candidate_source_id, run_source_id, event_stage, event_type,
                event_status, source_origin, source_family, provider, query,
                url, canonical_url, domain, title, document_id, chunk_id,
                claim_id, citation_key, task_id, coverage_ids_json,
                reason_code, message, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                       ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.event_id,
                event.workspace_id,
                event.research_run_id,
                event.attempt_id,
                event.candidate_source_id,
                event.run_source_id,
                event.event_stage,
                event.event_type,
                event.event_status,
                event.source_origin,
                event.source_family,
                event.provider,
                event.query,
                event.url,
                event.canonical_url,
                event.domain,
                event.title,
                event.document_id,
                event.chunk_id,
                event.claim_id,
                event.citation_key,
                event.task_id,
                _dump(event.coverage_ids),
                event.reason_code,
                event.message,
                _dump(event.payload),
                event.created_at.isoformat(),
            ),
        )

    def list_for_run(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        limit: int | None = 300,
    ) -> list[SourceLifecycleEvent]:
        with get_connection(self._db_path) as conn:
            sql = """SELECT * FROM source_lifecycle_events
                     WHERE workspace_id = ? AND research_run_id = ?
                     ORDER BY created_at ASC, event_stage ASC, event_type ASC"""
            params: tuple[Any, ...] = (workspace_id, research_run_id)
            if limit is not None:
                sql += " LIMIT ?"
                params = (workspace_id, research_run_id, limit)
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_source_lifecycle_event(dict(row)) for row in rows]


class RepairMergeSummaryRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def upsert(self, summary: RepairMergeSummary) -> RepairMergeSummary:
        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                """SELECT repair_summary_id, created_at
                   FROM repair_merge_summaries
                   WHERE child_run_id = ?""",
                (summary.child_run_id,),
            ).fetchone()
            repair_summary_id = (
                existing["repair_summary_id"]
                if existing
                else summary.repair_summary_id
            )
            created_at = (
                existing["created_at"] if existing else summary.created_at.isoformat()
            )
            conn.execute(
                """INSERT OR REPLACE INTO repair_merge_summaries
                   (repair_summary_id, workspace_id, root_run_id, parent_run_id,
                    child_run_id, relation_type, target_coverage_ids_json,
                    source_task_ids_json, repair_reason, child_status,
                    source_delta_json, evidence_delta_json, coverage_delta_json,
                    claim_delta_json, citation_delta_json, report_staleness_status,
                    verifier_rerun_recommended, warnings_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    repair_summary_id,
                    summary.workspace_id,
                    summary.root_run_id,
                    summary.parent_run_id,
                    summary.child_run_id,
                    summary.relation_type,
                    _dump(summary.target_coverage_ids),
                    _dump(summary.source_task_ids),
                    summary.repair_reason,
                    summary.child_status,
                    _dump(summary.source_delta),
                    _dump(summary.evidence_delta),
                    _dump(summary.coverage_delta),
                    _dump(summary.claim_delta),
                    _dump(summary.citation_delta),
                    summary.report_staleness_status,
                    1 if summary.verifier_rerun_recommended else 0,
                    _dump(summary.warnings),
                    created_at,
                    summary.updated_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get_by_child(summary.child_run_id)

    def get_by_child(self, child_run_id: str) -> RepairMergeSummary | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM repair_merge_summaries WHERE child_run_id = ?",
                (child_run_id,),
            ).fetchone()
        return _row_to_repair_merge_summary(dict(row)) if row else None

    def list_for_parent(
        self,
        *,
        workspace_id: str,
        parent_run_id: str,
    ) -> list[RepairMergeSummary]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM repair_merge_summaries
                   WHERE workspace_id = ? AND parent_run_id = ?
                   ORDER BY updated_at DESC""",
                (workspace_id, parent_run_id),
            ).fetchall()
        return [_row_to_repair_merge_summary(dict(row)) for row in rows]
