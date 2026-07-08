"""Report version service for report_review context."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.report_review.domain.enums import ReportVersionStatus
from open_deep_research_app.report_review.domain.errors import (
    REPORT_VERSION_ALREADY_COMPLETED,
    REPORT_VERSION_CONFLICT,
    REPORT_VERSION_NOT_FOUND,
    REPORT_VERSION_NOT_READY,
)
from open_deep_research_app.report_review.domain.models import (
    ReportVersion,
    ReportVersionSource,
)
from open_deep_research_app.report_review.domain.transitions import is_terminal_rv
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class ReportVersionService:
    def __init__(
        self,
        rv_repo: ReportVersionRepository,
        rv_source_repo: ReportVersionSourceRepository,
    ):
        self._rv_repo = rv_repo
        self._rv_source_repo = rv_source_repo

    def get_report_version(self, report_version_id: str) -> ReportVersion:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )
        return rv

    def list_by_root_run(self, root_run_id: str) -> list[ReportVersion]:
        return self._rv_repo.list_by_root_run(root_run_id)

    def list_by_workspace(self, workspace_id: str) -> list[ReportVersion]:
        return self._rv_repo.list_by_workspace(workspace_id)

    def create_report_version(
        self,
        workspace_id: str,
        root_run_id: str,
        source_set_checksum: str,
        run_ids: list[str],
        attempts: dict[str, str],
        roles: dict[str, str],
        created_by_message_id: str | None = None,
        parent_report_version_id: str | None = None,
    ) -> ReportVersion:
        existing = self._rv_repo.get_by_checksum(root_run_id, source_set_checksum)
        if existing is not None:
            raise AppError(
                code=REPORT_VERSION_CONFLICT,
                message="A report version with this source set already exists.",
                status_code=409,
            )

        latest = self._rv_repo.get_latest(root_run_id)
        version_number = (latest.version_number + 1) if latest else 1

        if version_number == 1:
            run_ids = [root_run_id]
            attempts = {}
            roles = {root_run_id: "root"}

        now = datetime.now(UTC)
        rv_id = uuid7_str()

        rv = ReportVersion(
            report_version_id=rv_id,
            workspace_id=workspace_id,
            root_run_id=root_run_id,
            version_number=version_number,
            parent_report_version_id=parent_report_version_id,
            status=ReportVersionStatus.queued,
            source_set_checksum=source_set_checksum,
            created_by_message_id=created_by_message_id,
            created_at=now,
            updated_at=now,
        )

        saved_rv = self._rv_repo.create(rv)

        for idx, rid in enumerate(run_ids):
            attempt_id = attempts.get(rid, "")
            role_value = roles.get(rid, "root")
            source = ReportVersionSource(
                report_version_source_id=uuid7_str(),
                report_version_id=rv_id,
                research_run_id=rid,
                attempt_id=attempt_id,
                source_role=role_value,
                selection_order=idx,
                include_evidence=True,
                include_trace=(rid == root_run_id),
                created_at=now,
            )
            self._rv_source_repo.create(source)

        return saved_rv

    def materialize_report(
        self,
        report_version_id: str,
    ) -> ReportVersion:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        if is_terminal_rv(rv.status):
            raise AppError(
                code=REPORT_VERSION_ALREADY_COMPLETED,
                message="Report version is already in a terminal state.",
                status_code=409,
            )

        if rv.status != ReportVersionStatus.queued:
            self._rv_repo.transition_status(
                report_version_id=report_version_id,
                from_status=rv.status,
                to_status=ReportVersionStatus.queued,
            )

        return self._rv_repo.get(report_version_id)

    def get_sources(self, report_version_id: str) -> list[ReportVersionSource]:
        return self._rv_source_repo.list_by_report_version(report_version_id)

    def ensure_terminal(self, report_version_id: str) -> ReportVersion:
        rv = self.get_report_version(report_version_id)
        if not is_terminal_rv(rv.status):
            raise AppError(
                code=REPORT_VERSION_NOT_READY,
                message="Report version is not in a terminal state.",
                status_code=425,
            )
        return rv
