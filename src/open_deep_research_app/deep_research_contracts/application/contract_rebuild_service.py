"""Rebuild app-level AgentX deep research contracts for historical data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.application.artifact_contract_service import (
    ArtifactContractService,
)
from open_deep_research_app.deep_research_contracts.application.baseline_snapshot_service import (
    BaselineSnapshotService,
)
from open_deep_research_app.deep_research_contracts.application.citation_graph_builder import (
    CitationGraphBuilder,
)
from open_deep_research_app.deep_research_contracts.application.claim_graph_builder import (
    ClaimGraphBuilder,
)
from open_deep_research_app.deep_research_contracts.application.repair_merge_service import (
    RepairMergeService,
)
from open_deep_research_app.deep_research_contracts.application.source_lifecycle_sync_service import (
    SourceLifecycleSyncService,
)
from open_deep_research_app.deep_research_contracts.domain.models import (
    ReportBaselineSnapshot,
    ResearchArtifactContract,
)


@dataclass(frozen=True)
class ContractRebuildResult:
    workspace_id: str
    target_type: str
    target_id: str
    artifact_contract_id: str | None = None
    artifact_contract_status: str | None = None
    baseline_snapshot_id: str | None = None
    baseline_status: str | None = None
    claim_graph_count: int | None = None
    citation_graph_count: int | None = None
    source_lifecycle_event_count: int | None = None
    repair_summary_count: int | None = None
    warnings: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "artifact_contract_id": self.artifact_contract_id,
            "artifact_contract_status": self.artifact_contract_status,
            "baseline_snapshot_id": self.baseline_snapshot_id,
            "baseline_status": self.baseline_status,
            "claim_graph_count": self.claim_graph_count,
            "citation_graph_count": self.citation_graph_count,
            "source_lifecycle_event_count": self.source_lifecycle_event_count,
            "repair_summary_count": self.repair_summary_count,
            "warnings": self.warnings or [],
        }


class ContractRebuildService:
    """Safe rebuild operations for completed or historical AgentX artifacts."""

    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._artifact_contract_service = ArtifactContractService(db_path)
        self._baseline_snapshot_service = BaselineSnapshotService(db_path)
        self._claim_graph_builder = ClaimGraphBuilder(db_path)
        self._citation_graph_builder = CitationGraphBuilder(db_path)
        self._source_lifecycle_sync_service = SourceLifecycleSyncService(db_path)
        self._repair_merge_service = RepairMergeService(db_path)

    def rebuild_run_contract(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
    ) -> ContractRebuildResult:
        run = self._require_run(workspace_id, research_run_id)
        contract = self._artifact_contract_service.build_latest_for_run(
            workspace_id=workspace_id,
            research_run_id=research_run_id,
        )
        if contract is None:
            raise AppError(
                code="AGENTX_CONTRACT_REBUILD_NO_ATTEMPT",
                message="Research run has no attempt to rebuild from.",
                status_code=409,
                details={"research_run_id": research_run_id},
            )
        return self._run_result(
            workspace_id=workspace_id,
            research_run_id=str(run["research_run_id"]),
            contract=contract,
        )

    def rebuild_report_baseline(
        self,
        *,
        workspace_id: str,
        report_version_id: str,
    ) -> ContractRebuildResult:
        report = self._require_report(workspace_id, report_version_id)
        contract = self._rebuild_report_artifact_contract(
            workspace_id=workspace_id,
            report_version_id=report_version_id,
            root_run_id=str(report["root_run_id"]),
        )
        snapshot = self._baseline_snapshot_service.build_for_report(report_version_id)
        if snapshot is None:
            raise AppError(
                code="AGENTX_BASELINE_REBUILD_FAILED",
                message="Report baseline snapshot could not be rebuilt.",
                status_code=409,
                details={"report_version_id": report_version_id},
            )
        claim_graph_items = self._claim_graph_builder.build_for_report(
            report_version_id
        )
        citation_graph_items = self._citation_graph_builder.build_for_report(
            report_version_id
        )
        warnings = []
        if contract is not None:
            warnings.extend(contract.warnings)
        warnings.extend(snapshot.warnings)
        return self._report_result(
            workspace_id=workspace_id,
            report_version_id=report_version_id,
            contract=contract,
            snapshot=snapshot,
            claim_graph_count=len(claim_graph_items),
            citation_graph_count=len(citation_graph_items),
            warnings=warnings,
        )

    def rebuild_report_claim_graph(
        self,
        *,
        workspace_id: str,
        report_version_id: str,
    ) -> ContractRebuildResult:
        self._require_report(workspace_id, report_version_id)
        items = self._claim_graph_builder.build_for_report(report_version_id)
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="report_claim_graph",
            target_id=report_version_id,
            claim_graph_count=len(items),
            warnings=[],
        )

    def rebuild_report_citation_graph(
        self,
        *,
        workspace_id: str,
        report_version_id: str,
    ) -> ContractRebuildResult:
        self._require_report(workspace_id, report_version_id)
        items = self._citation_graph_builder.build_for_report(report_version_id)
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="report_citation_graph",
            target_id=report_version_id,
            citation_graph_count=len(items),
            warnings=[],
        )

    def rebuild_run_source_lifecycle(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
    ) -> ContractRebuildResult:
        self._require_run(workspace_id, research_run_id)
        events = self._source_lifecycle_sync_service.rebuild_for_run(
            workspace_id=workspace_id,
            research_run_id=research_run_id,
        )
        warnings = []
        if events and all(
            event.payload.get("sync_source") == "read_model_rebuild"
            for event in events
        ):
            warnings.append(
                "source_lifecycle_events were rebuilt from read models; live "
                "execution-layer event emission is not proven by this rebuild."
            )
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="source_lifecycle",
            target_id=research_run_id,
            source_lifecycle_event_count=len(events),
            warnings=warnings,
        )

    def rebuild_run_repair_summary(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
    ) -> ContractRebuildResult:
        self._require_run(workspace_id, research_run_id)
        summaries = self._repair_merge_service.rebuild_for_parent_run(
            workspace_id=workspace_id,
            parent_run_id=research_run_id,
        )
        warnings = [
            warning
            for summary in summaries
            for warning in summary.warnings
        ]
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="repair_merge_summary",
            target_id=research_run_id,
            repair_summary_count=len(summaries),
            warnings=warnings,
        )

    def _rebuild_report_artifact_contract(
        self,
        *,
        workspace_id: str,
        report_version_id: str,
        root_run_id: str,
    ) -> ResearchArtifactContract | None:
        attempt = self._preferred_report_attempt(report_version_id, root_run_id)
        if attempt is None:
            return None
        return self._artifact_contract_service.build_for_run(
            workspace_id=workspace_id,
            research_run_id=root_run_id,
            attempt_id=attempt.get("attempt_id"),
            trace_dir=attempt.get("trace_dir"),
            artifact_dir=attempt.get("artifact_dir"),
            report_version_id=report_version_id,
        )

    def _require_run(self, workspace_id: str, research_run_id: str) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE research_run_id = ?",
                (research_run_id,),
            ).fetchone()
        if row is None:
            raise AppError(
                code="AGENTX_CONTRACT_REBUILD_RUN_NOT_FOUND",
                message="Research run not found.",
                status_code=404,
            )
        run = dict(row)
        if str(run["workspace_id"]) != workspace_id:
            raise AppError(
                code="AGENTX_CONTRACT_REBUILD_CROSS_WORKSPACE",
                message="Research run does not belong to this workspace.",
                status_code=403,
            )
        return run

    def _require_report(
        self,
        workspace_id: str,
        report_version_id: str,
    ) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM report_versions WHERE report_version_id = ?",
                (report_version_id,),
            ).fetchone()
        if row is None:
            raise AppError(
                code="AGENTX_BASELINE_REBUILD_REPORT_NOT_FOUND",
                message="Report version not found.",
                status_code=404,
            )
        report = dict(row)
        if str(report["workspace_id"]) != workspace_id:
            raise AppError(
                code="AGENTX_BASELINE_REBUILD_CROSS_WORKSPACE",
                message="Report version does not belong to this workspace.",
                status_code=403,
            )
        return report

    def _preferred_report_attempt(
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
                   ORDER BY
                     CASE WHEN rvs.research_run_id = ? THEN 0 ELSE 1 END,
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

    @staticmethod
    def _run_result(
        *,
        workspace_id: str,
        research_run_id: str,
        contract: ResearchArtifactContract,
    ) -> ContractRebuildResult:
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="research_run",
            target_id=research_run_id,
            artifact_contract_id=contract.artifact_contract_id,
            artifact_contract_status=contract.status.value,
            warnings=contract.warnings,
        )

    @staticmethod
    def _report_result(
        *,
        workspace_id: str,
        report_version_id: str,
        contract: ResearchArtifactContract | None,
        snapshot: ReportBaselineSnapshot,
        claim_graph_count: int,
        citation_graph_count: int,
        warnings: list[str],
    ) -> ContractRebuildResult:
        return ContractRebuildResult(
            workspace_id=workspace_id,
            target_type="report_version",
            target_id=report_version_id,
            artifact_contract_id=(
                contract.artifact_contract_id if contract is not None else None
            ),
            artifact_contract_status=(
                contract.status.value if contract is not None else None
            ),
            baseline_snapshot_id=snapshot.baseline_snapshot_id,
            baseline_status=snapshot.baseline_status.value,
            claim_graph_count=claim_graph_count,
            citation_graph_count=citation_graph_count,
            warnings=warnings,
        )
