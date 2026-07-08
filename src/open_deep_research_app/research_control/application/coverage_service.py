"""Coverage plan application service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.research_control.domain.canonical import (
    calculate_coverage_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory,
    CoveragePlanStatus,
    CoveragePriority,
    CoverageVersionStatus,
    GenerationMethod,
    PlanVersionStatus,
)
from open_deep_research_app.research_control.domain.errors import (
    COVERAGE_DRAFT_ALREADY_EXISTS,
    COVERAGE_DRAFT_GENERATION_FAILED,
    COVERAGE_PLAN_NOT_FOUND,
    COVERAGE_VALIDATION_FAILED,
    COVERAGE_VERSION_CONFLICT,
    COVERAGE_VERSION_NOT_DRAFT,
    COVERAGE_VERSION_NOT_FOUND,
    PLAN_VERSION_NOT_CONFIRMED,
    PLAN_VERSION_NOT_FOUND,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageItem as ProductCoverageItem,
)
from open_deep_research_app.research_control.domain.models import (
    CoveragePlan,
    CoveragePlanVersion,
)
from open_deep_research_app.research_control.domain.validators import (
    MINIMUM_COVERAGE_VALIDATOR,
)
from open_deep_research_app.research_control.infrastructure.llm_gateway import (
    generate_coverage_draft,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
)
from open_deep_research_app.workspace.activity_events import (
    WorkspaceActivityEventRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class CoveragePlanService:
    def __init__(
        self,
        coverage_repo: CoveragePlanRepository,
        plan_repo: ResearchPlanRepository,
    ):
        self._repo = coverage_repo
        self._plan_repo = plan_repo
        self._activity_repo = WorkspaceActivityEventRepository(
            getattr(coverage_repo, "_db_path", None)
        )

    def generate_draft_preview(
        self,
        workspace_id: str,
        plan_version_id: str,
        config,
    ) -> tuple[list[dict], dict]:
        plan = self._plan_repo.get_version(workspace_id, plan_version_id)
        if plan is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Plan version not found.",
                status_code=404,
            )
        if plan.status != PlanVersionStatus.confirmed:
            raise AppError(
                code=PLAN_VERSION_NOT_CONFIRMED,
                message="Plan must be confirmed before generating coverage draft.",
                status_code=422,
            )

        logger.info(
            "coverage_draft_generation_started",
            extra=request_log_extra(
                workspace_id=workspace_id,
                plan_version_id=plan_version_id,
            ),
        )
        try:
            items_data = generate_coverage_draft(
                plan_content=plan.content,
                config=config,
            )
        except Exception as exc:
            logger.error(
                "coverage_draft_generation_failed",
                extra=request_log_extra(
                    workspace_id=workspace_id,
                    error_code=COVERAGE_DRAFT_GENERATION_FAILED,
                    error_message=str(exc),
                ),
            )
            raise AppError(
                code=COVERAGE_DRAFT_GENERATION_FAILED,
                message="Failed to generate coverage draft.",
                status_code=502,
            ) from exc

        generation_info = {
            "method": GenerationMethod.llm_draft.value,
            "prompt_version": "phase4-coverage-v1",
        }
        logger.info(
            "coverage_draft_generation_completed",
            extra=request_log_extra(
                workspace_id=workspace_id,
            ),
        )
        return items_data, generation_info

    def create_coverage_plan(
        self,
        workspace_id: str,
        research_plan_id: str,
        plan_version_id: str,
        items_data: list[dict],
        generation_method: GenerationMethod = GenerationMethod.manual,
        generation_metadata: dict | None = None,
    ) -> CoveragePlanVersion:
        plan = self._plan_repo.get_version(workspace_id, plan_version_id)
        if plan is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Plan version not found.",
                status_code=404,
            )
        if plan.status != PlanVersionStatus.confirmed:
            raise AppError(
                code=PLAN_VERSION_NOT_CONFIRMED,
                message="Plan must be confirmed to create coverage.",
                status_code=422,
            )

        items = self._build_items(items_data)
        content_hash = calculate_coverage_content_hash(items)

        existing = self._repo.get_plan_by_research_plan(workspace_id, research_plan_id)
        now = _utc_now()

        if existing:
            try:
                version = self._repo.create_new_version(
                    coverage_plan_id=existing.coverage_plan_id,
                    workspace_id=workspace_id,
                    research_plan_id=research_plan_id,
                    plan_version_id=plan_version_id,
                    items=items,
                    generation_method=generation_method,
                    generation_metadata=generation_metadata,
                )
            except ValueError as exc:
                raise AppError(
                    code=COVERAGE_DRAFT_ALREADY_EXISTS,
                    message=str(exc),
                    status_code=409,
                ) from exc
        else:
            coverage_plan_id = uuid7_str()
            version_id = uuid7_str()

            coverage_plan = CoveragePlan(
                coverage_plan_id=coverage_plan_id,
                workspace_id=workspace_id,
                research_plan_id=research_plan_id,
                status=CoveragePlanStatus.active,
                latest_version_id=version_id,
                latest_version_number=1,
                created_at=now,
                updated_at=now,
            )
            version = CoveragePlanVersion(
                coverage_version_id=version_id,
                coverage_plan_id=coverage_plan_id,
                workspace_id=workspace_id,
                research_plan_id=research_plan_id,
                plan_version_id=plan_version_id,
                version_number=1,
                status=CoverageVersionStatus.draft,
                items=items,
                content_hash=content_hash,
                generation_method=generation_method,
                generation_metadata=generation_metadata or {},
                created_at=now,
                updated_at=now,
            )
            _, version = self._repo.create_plan_with_version(coverage_plan, version)

        logger.info(
            "coverage_plan_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                coverage_version_id=version.coverage_version_id,
            ),
        )
        return version

    def create_new_version(
        self,
        workspace_id: str,
        coverage_plan_id: str,
        plan_version_id: str,
        items_data: list[dict],
        based_on_version_id: str | None = None,
    ) -> CoveragePlanVersion:
        plan = self._plan_repo.get_version(workspace_id, plan_version_id)
        if plan is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Plan version not found.",
                status_code=404,
            )
        if plan.status != PlanVersionStatus.confirmed:
            raise AppError(
                code=PLAN_VERSION_NOT_CONFIRMED,
                message="Plan must be confirmed.",
                status_code=422,
            )

        coverage_plan = self._repo.get_plan(workspace_id, coverage_plan_id)
        if coverage_plan is None:
            raise AppError(
                code=COVERAGE_PLAN_NOT_FOUND,
                message="Coverage plan not found.",
                status_code=404,
            )

        items = self._build_items(items_data)
        try:
            version = self._repo.create_new_version(
                coverage_plan_id=coverage_plan_id,
                workspace_id=workspace_id,
                research_plan_id=coverage_plan.research_plan_id,
                plan_version_id=plan_version_id,
                items=items,
                based_on_version_id=based_on_version_id,
            )
        except ValueError as exc:
            raise AppError(
                code=COVERAGE_DRAFT_ALREADY_EXISTS,
                message=str(exc),
                status_code=409,
            ) from exc

        logger.info(
            "coverage_version_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                coverage_version_id=version.coverage_version_id,
            ),
        )
        return version

    def replace_draft_items(
        self,
        workspace_id: str,
        coverage_version_id: str,
        expected_content_hash: str,
        items_data: list[dict],
    ) -> CoveragePlanVersion:
        version = self._repo.get_version(workspace_id, coverage_version_id)
        if version is None:
            raise AppError(
                code=COVERAGE_VERSION_NOT_FOUND,
                message="Coverage version not found.",
                status_code=404,
            )
        if version.status != CoverageVersionStatus.draft:
            raise AppError(
                code=COVERAGE_VERSION_NOT_DRAFT,
                message="Only draft versions can be edited.",
                status_code=409,
            )

        items = self._build_items(items_data)
        try:
            result = self._repo.replace_draft_items(
                coverage_version_id=coverage_version_id,
                expected_content_hash=expected_content_hash,
                items=items,
            )
        except ValueError as exc:
            error_msg = str(exc)
            if "NOT_DRAFT" in error_msg:
                code = COVERAGE_VERSION_NOT_DRAFT
            elif "CONFLICT" in error_msg:
                code = COVERAGE_VERSION_CONFLICT
            else:
                code = COVERAGE_VERSION_NOT_FOUND
            raise AppError(
                code=code,
                message=error_msg,
                status_code=409 if code != COVERAGE_VERSION_NOT_FOUND else 404,
            ) from exc

        logger.info(
            "coverage_version_updated",
            extra=request_log_extra(
                workspace_id=workspace_id,
                coverage_version_id=coverage_version_id,
            ),
        )
        self._activity_repo.record(
            workspace_id=workspace_id,
            event_type="coverage_plan_edited",
            item_type="coverage",
            item_id=coverage_version_id,
            parent_id=result.coverage_plan_id,
            title=f"Coverage v{result.version_number} edited",
            status=result.status.value,
            metadata={
                "coverage_plan_id": result.coverage_plan_id,
                "coverage_version_id": result.coverage_version_id,
                "version_number": result.version_number,
                "research_plan_id": result.research_plan_id,
                "plan_version_id": result.plan_version_id,
            },
        )
        return result

    def confirm_version(
        self,
        workspace_id: str,
        coverage_version_id: str,
        expected_content_hash: str,
    ) -> CoveragePlanVersion:
        version = self._repo.get_version(workspace_id, coverage_version_id)
        if version is None:
            raise AppError(
                code=COVERAGE_VERSION_NOT_FOUND,
                message="Coverage version not found.",
                status_code=404,
            )

        if version.status == CoverageVersionStatus.confirmed:
            if version.content_hash == expected_content_hash:
                return version
            raise AppError(
                code=COVERAGE_VERSION_CONFLICT,
                message="Version is already confirmed with different hash.",
                status_code=409,
            )

        if version.status == CoverageVersionStatus.stale:
            raise AppError(
                code=COVERAGE_VERSION_CONFLICT,
                message="Stale coverage cannot be confirmed.",
                status_code=409,
            )

        if version.status != CoverageVersionStatus.draft:
            raise AppError(
                code=COVERAGE_VERSION_NOT_DRAFT,
                message="Only draft versions can be confirmed.",
                status_code=409,
            )

        plan = self._plan_repo.get_version(workspace_id, version.plan_version_id)
        if plan is None:
            raise AppError(
                code=PLAN_VERSION_NOT_FOUND,
                message="Bound plan version not found.",
                status_code=404,
            )

        result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(version, plan)
        errors = [d for d in result.diagnostics if d.severity == "error"]
        if errors:
            raise AppError(
                code=COVERAGE_VALIDATION_FAILED,
                message="Coverage validation failed.",
                status_code=422,
                details={"diagnostics": [e.model_dump(mode="json") for e in errors]},
            )

        confirmed = self._repo.confirm_version(coverage_version_id)
        logger.info(
            "coverage_version_confirmed",
            extra=request_log_extra(
                workspace_id=workspace_id,
                coverage_version_id=coverage_version_id,
            ),
        )
        return confirmed

    def get_plan(self, workspace_id: str, coverage_plan_id: str) -> CoveragePlan | None:
        return self._repo.get_plan(workspace_id, coverage_plan_id)

    def get_version(
        self,
        workspace_id: str,
        coverage_version_id: str,
    ) -> CoveragePlanVersion | None:
        return self._repo.get_version(workspace_id, coverage_version_id)

    def list_versions(self, coverage_plan_id: str) -> list[CoveragePlanVersion]:
        return self._repo.list_versions(coverage_plan_id)

    def _build_items(self, items_data: list[dict]) -> list[ProductCoverageItem]:
        items = []
        for idx, data in enumerate(items_data):
            item_id = data.get("coverage_item_id") or uuid7_str()
            category = data.get("category", "custom")
            if isinstance(category, str):
                try:
                    category = CoverageCategory(category)
                except ValueError:
                    category = CoverageCategory.custom
            priority = data.get("priority", "medium")
            if isinstance(priority, str):
                try:
                    priority = CoveragePriority(priority)
                except ValueError:
                    priority = CoveragePriority.medium

            items.append(ProductCoverageItem(
                coverage_item_id=item_id,
                item_key=data.get("item_key", f"item_{idx + 1:03d}"),
                title=data.get("title", ""),
                description=data.get("description", ""),
                rationale=data.get("rationale"),
                category=category,
                priority=priority,
                acceptance_criteria=data.get("acceptance_criteria", []),
                required_source_families=data.get("required_source_families", []),
                minimum_evidence_count=data.get("minimum_evidence_count", 1),
                dependencies=data.get("dependencies", []),
                related_key_question_keys=data.get("related_key_question_keys", []),
                expected_output=data.get("expected_output"),
                notes=data.get("notes"),
                display_order=data.get("display_order", idx),
            ))
        return items
