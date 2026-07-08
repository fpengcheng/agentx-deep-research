"""Research plan application service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.research_control.domain.canonical import (
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)
from open_deep_research_app.research_control.domain.errors import (
    PLAN_DRAFT_ALREADY_EXISTS,
    PLAN_DRAFT_GENERATION_FAILED,
    PLAN_VALIDATION_FAILED,
    PLAN_VERSION_CONFLICT,
    PLAN_VERSION_NOT_DRAFT,
    PLAN_VERSION_NOT_FOUND,
    RESEARCH_PLAN_ARCHIVED,
    RESEARCH_PLAN_NOT_FOUND,
)
from open_deep_research_app.research_control.domain.models import (
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
)
from open_deep_research_app.research_control.domain.validators import (
    PLAN_VALIDATOR,
)
from open_deep_research_app.research_control.infrastructure.llm_gateway import (
    generate_plan_draft,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    ResearchPlanRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _now_iso() -> str:
    return _utc_now().isoformat()


class ResearchPlanService:
    def __init__(
        self,
        plan_repo: ResearchPlanRepository,
        workspace_repo=None,
        settings_repo=None,
    ):
        self._repo = plan_repo
        self._workspace_repo = workspace_repo
        self._settings_repo = settings_repo

    def create_plan(
        self,
        workspace_id: str,
        content: ResearchPlanContent,
        generation_method: GenerationMethod = GenerationMethod.manual,
        generation_metadata: dict | None = None,
        created_from_message_id: str | None = None,
    ) -> ResearchPlanVersion:
        now = _utc_now()
        content_hash = calculate_plan_content_hash(content)

        plan_id = uuid7_str()
        version_id = uuid7_str()

        plan = ResearchPlan(
            research_plan_id=plan_id,
            workspace_id=workspace_id,
            title=content.title,
            status=ResearchPlanStatus.active,
            latest_version_id=version_id,
            latest_version_number=1,
            created_at=now,
            updated_at=now,
        )

        version = ResearchPlanVersion(
            plan_version_id=version_id,
            research_plan_id=plan_id,
            workspace_id=workspace_id,
            version_number=1,
            status=PlanVersionStatus.draft,
            content=content,
            content_hash=content_hash,
            created_from_message_id=created_from_message_id,
            generation_method=generation_method,
            generation_metadata=generation_metadata or {},
            created_at=now,
            updated_at=now,
        )

        _, saved = self._repo.create_plan_with_version(plan, version)
        logger.info(
            "research_plan_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                research_plan_id=plan_id,
                plan_version_id=version_id,
            ),
        )
        return saved

    def generate_draft_preview(
        self,
        workspace_id: str,
        research_question: str,
        config,
        *,
        conversation_id: str | None = None,
        source_catalog: str = "",
        conversation_context: str = "",
        user_constraints: str = "",
    ) -> tuple[ResearchPlanContent, dict]:
        logger.info(
            "plan_draft_generation_started",
            extra=request_log_extra(
                workspace_id=workspace_id,
                conversation_id=conversation_id,
            ),
        )
        try:
            content = generate_plan_draft(
                research_question=research_question,
                config=config,
                source_catalog=source_catalog,
                conversation_context=conversation_context,
                user_constraints=user_constraints,
            )
        except Exception as exc:
            logger.error(
                "plan_draft_generation_failed",
                extra=request_log_extra(
                    workspace_id=workspace_id,
                    error_code=PLAN_DRAFT_GENERATION_FAILED,
                    error_message=str(exc),
                ),
            )
            raise AppError(
                code=PLAN_DRAFT_GENERATION_FAILED,
                message="Failed to generate plan draft.",
                status_code=502,
            ) from exc

        generation_info = {
            "method": GenerationMethod.llm_draft.value,
            "prompt_version": "phase4-plan-v1",
        }
        logger.info(
            "plan_draft_generation_completed",
            extra=request_log_extra(
                workspace_id=workspace_id,
                generation_method="llm_draft",
            ),
        )
        return content, generation_info

    def replace_draft(
        self,
        workspace_id: str,
        plan_version_id: str,
        expected_content_hash: str,
        content: ResearchPlanContent,
    ) -> ResearchPlanVersion:
        version = self._repo.get_version(workspace_id, plan_version_id)
        if version is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Plan version not found.",
                status_code=404,
            )
        if version.status != PlanVersionStatus.draft:
            raise AppError(
                code=PLAN_VERSION_NOT_DRAFT,
                message="Only draft versions can be edited.",
                status_code=409,
            )

        new_hash = calculate_plan_content_hash(content)
        try:
            result = self._repo.replace_draft_content(
                plan_version_id=plan_version_id,
                expected_content_hash=expected_content_hash,
                new_content=content,
                new_content_hash=new_hash,
                updated_at=_utc_now(),
            )
        except ValueError as exc:
            error_msg = str(exc)
            if "NOT_DRAFT" in error_msg:
                code = PLAN_VERSION_NOT_DRAFT
            elif "CONFLICT" in error_msg:
                code = PLAN_VERSION_CONFLICT
            else:
                code = PLAN_VERSION_NOT_FOUND
            raise AppError(
                code=code,
                message=error_msg,
                status_code=409 if code != PLAN_VERSION_NOT_FOUND else 404,
            ) from exc

        logger.info(
            "research_plan_version_updated",
            extra=request_log_extra(
                workspace_id=workspace_id,
                plan_version_id=plan_version_id,
            ),
        )
        return result

    def create_new_version(
        self,
        workspace_id: str,
        research_plan_id: str,
        base_version_id: str,
        content: ResearchPlanContent | None = None,
    ) -> ResearchPlanVersion:
        plan = self._repo.get_plan(workspace_id, research_plan_id)
        if plan is None:
            raise AppError(
                code=RESEARCH_PLAN_NOT_FOUND,
                message="Research plan not found.",
                status_code=404,
            )
        if plan.status == ResearchPlanStatus.archived:
            raise AppError(
                code=RESEARCH_PLAN_ARCHIVED,
                message="Archived plans cannot have new versions.",
                status_code=409,
            )

        base = self._repo.get_version(workspace_id, base_version_id)
        if base is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Base version not found.",
                status_code=404,
            )

        if content is None:
            content = base.content

        try:
            version = self._repo.create_new_version(
                research_plan_id=research_plan_id,
                workspace_id=workspace_id,
                content=content,
                based_on_version_id=base_version_id,
                generation_method=GenerationMethod.manual,
            )
        except ValueError as exc:
            error_msg = str(exc)
            raise AppError(
                code=PLAN_DRAFT_ALREADY_EXISTS,
                message=error_msg,
                status_code=409,
            ) from exc

        logger.info(
            "research_plan_version_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                research_plan_id=research_plan_id,
                plan_version_id=version.plan_version_id,
            ),
        )
        return version

    def confirm_version(
        self,
        workspace_id: str,
        plan_version_id: str,
        expected_content_hash: str,
    ) -> ResearchPlanVersion:
        version = self._repo.get_version(workspace_id, plan_version_id)
        if version is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Plan version not found.",
                status_code=404,
            )

        if version.status == PlanVersionStatus.confirmed:
            if version.content_hash == expected_content_hash:
                return version
            raise AppError(
                code=PLAN_VERSION_CONFLICT,
                message="Version is already confirmed with different hash.",
                status_code=409,
            )

        if version.status != PlanVersionStatus.draft:
            raise AppError(
                code=PLAN_VERSION_NOT_DRAFT,
                message="Only draft versions can be confirmed.",
                status_code=409,
            )

        diagnostics = PLAN_VALIDATOR.validate_for_confirmation(version)
        errors = [d for d in diagnostics if d.severity == "error"]
        if errors:
            raise AppError(
                code=PLAN_VALIDATION_FAILED,
                message="Plan validation failed.",
                status_code=422,
                details={"diagnostics": [e.model_dump(mode="json") for e in errors]},
            )

        result = self._repo.confirm_version(plan_version_id)
        logger.info(
            "research_plan_version_confirmed",
            extra=request_log_extra(
                workspace_id=workspace_id,
                plan_version_id=plan_version_id,
            ),
        )
        return result

    def archive_plan(self, workspace_id: str, research_plan_id: str) -> None:
        plan = self._repo.get_plan(workspace_id, research_plan_id)
        if plan is None:
            raise AppError(
                code=RESEARCH_PLAN_NOT_FOUND,
                message="Research plan not found.",
                status_code=404,
            )
        self._repo.archive_plan(research_plan_id)
        logger.info(
            "research_plan_archived",
            extra=request_log_extra(
                workspace_id=workspace_id,
                research_plan_id=research_plan_id,
            ),
        )

    def get_plan(self, workspace_id: str, research_plan_id: str) -> ResearchPlan | None:
        return self._repo.get_plan(workspace_id, research_plan_id)

    def list_plans(self, workspace_id: str) -> list[ResearchPlan]:
        return self._repo.list_plans(workspace_id)

    def get_version(
        self,
        workspace_id: str,
        plan_version_id: str,
    ) -> ResearchPlanVersion | None:
        return self._repo.get_version(workspace_id, plan_version_id)

    def list_versions(self, research_plan_id: str) -> list[ResearchPlanVersion]:
        return self._repo.list_versions(research_plan_id)
