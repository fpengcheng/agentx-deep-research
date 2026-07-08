"""Verifier lite service for report_review context."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.report_review.domain.enums import (
    FindingSeverity,
    VerificationFindingType,
    VerificationRunStatus,
    VerifierMode,
)
from open_deep_research_app.report_review.domain.errors import (
    REPORT_VERSION_NOT_FOUND,
    VERIFICATION_RUN_CONFLICT,
    VERIFICATION_RUN_NOT_FOUND,
    VERIFICATION_RUN_NOT_READY,
    VERIFIER_LITE_UNSUPPORTED_MODE,
)
from open_deep_research_app.report_review.domain.models import (
    VerificationFinding,
    VerificationRun,
    VerifierLiteResult,
)
from open_deep_research_app.report_review.domain.transitions import is_terminal_rv
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    VerificationFindingRepository,
    VerificationRunRepository,
)
from open_deep_research_app.report_review.infrastructure.verifier_gateway import (
    VerifierGateway,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class VerifierLiteService:
    def __init__(
        self,
        vr_repo: VerificationRunRepository,
        finding_repo: VerificationFindingRepository,
        rv_repo: ReportVersionRepository,
        verifier_gateway: VerifierGateway,
    ):
        self._vr_repo = vr_repo
        self._finding_repo = finding_repo
        self._rv_repo = rv_repo
        self._verifier_gateway = verifier_gateway

    def create_verification_run(
        self,
        workspace_id: str,
        report_version_id: str,
        verifier_mode: str = "deterministic_lite",
        verifier_version: str = "1.0",
    ) -> VerificationRun:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        if not is_terminal_rv(rv.status):
            raise AppError(
                code=VERIFICATION_RUN_NOT_READY,
                message="Report version must be completed before verification.",
                status_code=409,
            )

        try:
            mode = VerifierMode(verifier_mode)
        except ValueError as exc:
            raise AppError(
                code=VERIFIER_LITE_UNSUPPORTED_MODE,
                message=f"Unsupported verifier mode: {verifier_mode}",
                status_code=400,
            ) from exc

        if mode not in {
            VerifierMode.deterministic_lite,
            VerifierMode.semantic_lite,
            VerifierMode.existing_audit,
        }:
            raise AppError(
                code=VERIFIER_LITE_UNSUPPORTED_MODE,
                message=(
                    "Research Workspace verification currently supports only "
                    "report-scoped lite modes and existing core Red-Blue audits."
                ),
                status_code=400,
                details={
                    "allowed_modes": [
                        VerifierMode.deterministic_lite.value,
                        VerifierMode.semantic_lite.value,
                        VerifierMode.existing_audit.value,
                    ],
                    "requested_mode": mode.value,
                },
            )

        from open_deep_research_app.research_progression.domain.evidence_refs import (
            calculate_source_set_checksum,
        )

        input_checksum = calculate_source_set_checksum(
            [rv.root_run_id], {}, {"root": "root"}
        )

        existing = self._vr_repo.get_by_unique(
            report_version_id, mode.value, verifier_version, input_checksum
        )
        if existing is not None:
            raise AppError(
                code=VERIFICATION_RUN_CONFLICT,
                message="A verification run with these parameters already exists.",
                status_code=409,
            )

        now = datetime.now(UTC)

        vr = VerificationRun(
            verification_run_id=uuid7_str(),
            workspace_id=workspace_id,
            report_version_id=report_version_id,
            status=VerificationRunStatus.queued,
            verifier_mode=mode,
            verifier_version=verifier_version,
            source_contract_version="1.0",
            input_checksum=input_checksum,
            created_at=now,
            updated_at=now,
        )

        return self._vr_repo.create(vr)

    def get_verification_run(self, verification_run_id: str) -> VerificationRun:
        vr = self._vr_repo.get(verification_run_id)
        if vr is None:
            raise AppError(
                code=VERIFICATION_RUN_NOT_FOUND,
                message="Verification run not found.",
                status_code=404,
            )
        return vr

    def get_findings(
        self, verification_run_id: str
    ) -> list[VerificationFinding]:
        vr = self._vr_repo.get(verification_run_id)
        if vr is None:
            raise AppError(
                code=VERIFICATION_RUN_NOT_FOUND,
                message="Verification run not found.",
                status_code=404,
            )
        return self._finding_repo.list_by_verification_run(verification_run_id)

    def retry_failed_verification(
        self,
        verification_run_id: str,
        workspace_id: str | None = None,
    ) -> VerificationRun:
        vr = self.get_verification_run(verification_run_id)
        if workspace_id is not None and vr.workspace_id != workspace_id:
            raise AppError(
                code=VERIFICATION_RUN_NOT_FOUND,
                message="Verification run not found in this workspace.",
                status_code=404,
            )
        if vr.status != VerificationRunStatus.failed:
            raise AppError(
                code=VERIFICATION_RUN_NOT_READY,
                message="Only failed verification runs can be retried.",
                status_code=409,
            )

        self._finding_repo.delete_by_verification_run(verification_run_id)
        updated = self._vr_repo.reset_failed_to_queued(verification_run_id)
        if updated is None:
            raise AppError(
                code=VERIFICATION_RUN_NOT_READY,
                message="Verification run is no longer retryable.",
                status_code=409,
            )
        return updated

    def execute_verification(
        self,
        verification_run_id: str,
        report_content: str = "",
        evidence_entries: list[dict[str, Any]] | None = None,
    ) -> VerifierLiteResult:
        vr = self.get_verification_run(verification_run_id)

        if vr.status not in {
            VerificationRunStatus.queued,
            VerificationRunStatus.running,
        }:
            raise AppError(
                code=VERIFICATION_RUN_NOT_READY,
                message="Verification run is not in an executable state.",
                status_code=409,
            )

        if vr.status == VerificationRunStatus.queued:
            self._vr_repo.transition_status(
                verification_run_id=verification_run_id,
                from_status=VerificationRunStatus.queued,
                to_status=VerificationRunStatus.running,
            )

        try:
            result = self._verifier_gateway.execute_verifier_lite(
                verification_run=vr,
                report_content=report_content,
                evidence_entries=evidence_entries or [],
            )

            for finding in result.findings:
                self._finding_repo.create(finding)

            self._vr_repo.mark_completed(
                verification_run_id=verification_run_id,
                completed_at=datetime.now(UTC).isoformat(),
                summary_json=result.summary_json,
            )

            return result

        except Exception as exc:
            logger.exception("Verification failed for %s", verification_run_id)
            self._vr_repo.transition_status(
                verification_run_id=verification_run_id,
                from_status=VerificationRunStatus.running,
                to_status=VerificationRunStatus.failed,
            )
            raise AppError(
                code=VERIFICATION_RUN_NOT_FOUND,
                message=f"Verification execution failed: {exc}",
                status_code=500,
            ) from exc

    def seed_initial_finding(self, verification_run_id: str) -> VerificationFinding:
        vr = self.get_verification_run(verification_run_id)
        now = datetime.now(UTC)

        finding = VerificationFinding(
            finding_id=uuid7_str(),
            verification_run_id=verification_run_id,
            finding_type=VerificationFindingType.weak_coverage,
            severity=FindingSeverity.warning,
            subject_type="coverage",
            subject_ref=f"auto:{vr.report_version_id}",
            message="Automatic coverage scan pending detailed verification.",
            confidence=0.3,
            coverage_ids_json="[]",
            citation_refs_json="[]",
            evidence_refs_json="[]",
            created_at=now,
        )

        return self._finding_repo.create(finding)
