"""Follow-up context service for report_review context."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.report_review.domain.enums import FollowupContextStatus
from open_deep_research_app.report_review.domain.errors import (
    FOLLOWUP_CONTEXT_CONFLICT,
    FOLLOWUP_CONTEXT_NOT_FOUND,
    FOLLOWUP_SCOPE_INVALID,
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.report_review.domain.models import (
    FollowupScope,
    ReportFollowupContext,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportFollowupContextRepository,
    ReportVersionRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class FollowupContextService:
    def __init__(
        self,
        fu_repo: ReportFollowupContextRepository,
        rv_repo: ReportVersionRepository,
    ):
        self._fu_repo = fu_repo
        self._rv_repo = rv_repo

    def create_followup_context(
        self,
        report_version_id: str,
        conversation_id: str,
        scope_checksum: str,
        scope_mode: str = "strict_report",
        scope_manifest_json: str | None = None,
        allow_workspace_latest: bool = False,
        allow_external_search: bool = False,
    ) -> ReportFollowupContext:
        if scope_mode == "strict_report":
            if allow_workspace_latest:
                raise AppError(
                    code=FOLLOWUP_SCOPE_INVALID,
                    message="strict_report mode does not allow workspace-latest search.",
                    status_code=400,
                )
            if allow_external_search:
                raise AppError(
                    code=FOLLOWUP_SCOPE_INVALID,
                    message="strict_report mode does not allow external search.",
                    status_code=400,
                )

        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        existing = self._fu_repo.get_by_conversation(conversation_id)
        if existing is not None:
            raise AppError(
                code=FOLLOWUP_CONTEXT_CONFLICT,
                message="A follow-up context already exists for this conversation.",
                status_code=409,
            )

        now = datetime.now(UTC)

        ctx = ReportFollowupContext(
            followup_context_id=uuid7_str(),
            workspace_id=rv.workspace_id,
            conversation_id=conversation_id,
            report_version_id=report_version_id,
            scope_checksum=scope_checksum,
            scope_mode=scope_mode,
            scope_manifest_json=scope_manifest_json,
            allow_workspace_latest=allow_workspace_latest,
            allow_external_search=allow_external_search,
            status=FollowupContextStatus.active,
            created_at=now,
            updated_at=now,
        )

        return self._fu_repo.create(ctx)

    def build_followup_scope(
        self, followup_context_id: str
    ) -> FollowupScope:
        ctx = self._fu_repo.get(followup_context_id)
        if ctx is None:
            raise AppError(
                code=FOLLOWUP_CONTEXT_NOT_FOUND,
                message="Follow-up context not found.",
                status_code=404,
            )

        rv = self._rv_repo.get(ctx.report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        return FollowupScope(
            followup_context_id=ctx.followup_context_id,
            report_version_id=ctx.report_version_id,
            conversation_id=ctx.conversation_id,
            scope_checksum=ctx.scope_checksum,
            scope_mode=ctx.scope_mode,
            root_run_ids=[rv.root_run_id],
            allow_workspace_latest=ctx.allow_workspace_latest,
            allow_external_search=ctx.allow_external_search,
        )

    def archive(self, followup_context_id: str) -> ReportFollowupContext | None:
        return self._fu_repo.transition_status(
            followup_context_id=followup_context_id,
            to_status=FollowupContextStatus.archived,
        )
