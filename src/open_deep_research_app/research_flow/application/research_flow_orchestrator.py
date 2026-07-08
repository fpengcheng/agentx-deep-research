"""Research Flow orchestrator — auto-advancement logic."""

import asyncio
import logging
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.messages import HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.coverage import generate_coverage_plan as generate_core_coverage_plan
from open_deep_research.coverage.schemas import CoveragePlan as CoreCoveragePlan
from open_deep_research_app.model_routes.resolver import (
    DEFAULT_BASE_MODEL,
    model_for_route,
    resolve_model_matrix,
)
from open_deep_research_app.report_review.application.report_generation_service import (
    ReportGenerationService,
)
from open_deep_research_app.report_review.application.report_version_service import (
    ReportVersionService,
)
from open_deep_research_app.report_review.domain.enums import (
    ReportVersionStatus,
    SourceRole,
)
from open_deep_research_app.report_review.domain.models import (
    ReportVersion,
    ReportVersionSource,
)
from open_deep_research_app.report_review.infrastructure.composite_report_writer_adapter import (
    CompositeReportWriterAdapter,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_control.application.coverage_service import (
    CoveragePlanService,
)
from open_deep_research_app.research_control.application.plan_service import (
    ResearchPlanService,
)
from open_deep_research_app.research_control.application.research_input_compiler import (
    ResearchInputCompiler,
)
from open_deep_research_app.research_control.domain.enums import (
    CoveragePriority,
    GenerationMethod,
)
from open_deep_research_app.research_control.domain.models import (
    KeyResearchQuestion,
    OutputRequirements,
    ResearchConstraints,
    ResearchPlanContent,
    ResearchScope,
    SourcePolicy,
)
from open_deep_research_app.research_control.infrastructure.llm_gateway import (
    generate_coverage_draft,  # noqa: F401 - kept for existing test patch targets.
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
    SnapshotRepository,
)
from open_deep_research_app.research_flow.domain.enums import ResearchSessionStatus
from open_deep_research_app.research_flow.domain.errors import (
    active_session_exists,
    coverage_plan_generation_failed,
    dag_plan_generation_failed,
    dag_plan_validation_failed,
    invalid_stage_for_action,
    run_start_failed,
    session_not_cancellable,
    snapshot_compile_failed,
)
from open_deep_research_app.research_flow.domain.models import (
    DAGPlanDraft,
    DAGTaskDraft,
    ResearchSession,
)
from open_deep_research_app.research_flow.repository import ResearchSessionRepository
from open_deep_research_app.research_progression.domain.evidence_refs import (
    calculate_source_set_checksum,
)
from open_deep_research_app.research_runs.application.run_service import (
    ResearchRunService,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)
from open_deep_research_app.storage.paths import get_app_db_path, get_workspace_root
from open_deep_research_app.workspace.activity_events import (
    WorkspaceActivityEventRepository,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)

logger = logging.getLogger(__name__)

LLM_MODEL = DEFAULT_BASE_MODEL


def _session_model_for_route(session: ResearchSession, route: str) -> str:
    compact, resolved = resolve_model_matrix(session.model_matrix)
    return model_for_route(resolved, route, compact["base_model"])


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _run_coroutine_sync(coro):
    """Run an async planner from this sync orchestrator without global loop patching."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result: dict[str, object] = {}

    def runner() -> None:
        try:
            result["value"] = asyncio.run(coro)
        except BaseException as exc:  # pragma: no cover - re-raised in caller
            result["error"] = exc

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result.get("value")


class ResearchFlowOrchestrator:
    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else get_app_db_path()
        self._repo = ResearchSessionRepository(self._db_path)

    def start_session(self, session: ResearchSession) -> ResearchSession:
        existing = self._repo.find_active_by_workspace(session.workspace_id)
        if existing and existing.research_session_id != session.research_session_id:
            raise active_session_exists(session.workspace_id)

        session.status = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
        session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
        self._repo.create(session)

        try:
            self._generate_coverage_plan(session)
        except Exception as exc:
            session.status = ResearchSessionStatus.FAILED.value
            session.failed_stage = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
            session.error_code = "COVERAGE_PLAN_GENERATION_FAILED"
            session.error_message = str(exc)[:500]
            session.retryable = True
            self._repo.update(session)
            raise

        return session

    def update_coverage_plan(self, session: ResearchSession, items: list[dict]) -> ResearchSession:
        if session.status != ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value:
            raise invalid_stage_for_action("update coverage plan", session.status)

        cov_repo = CoveragePlanRepository(self._db_path)
        plan_repo = ResearchPlanRepository(self._db_path)
        cs = CoveragePlanService(cov_repo, plan_repo)

        version = cov_repo.get_version(session.workspace_id, session.coverage_version_id)
        current_hash = version.content_hash if version else ""
        merged_items = self._merge_coverage_item_contract_fields(
            version.items if version else [],
            items,
        )

        cs.replace_draft_items(
            session.workspace_id,
            session.coverage_version_id,
            current_hash,
            merged_items,
        )
        return self._repo.get(session.research_session_id) or session

    def confirm_coverage_plan(self, session: ResearchSession) -> ResearchSession:
        if session.status != ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value:
            raise invalid_stage_for_action("confirm coverage plan", session.status)

        session.status = ResearchSessionStatus.COVERAGE_PLAN_CONFIRMING.value
        session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_CONFIRMING.value
        self._repo.update(session)

        try:
            cov_repo = CoveragePlanRepository(self._db_path)
            plan_repo = ResearchPlanRepository(self._db_path)
            cs = CoveragePlanService(cov_repo, plan_repo)

            version = cov_repo.get_version(session.workspace_id, session.coverage_version_id)
            if version and self._coverage_items_need_contract_repair(version.items):
                repaired_items = self._repair_coverage_item_contract_fields(version.items)
                version = cs.replace_draft_items(
                    session.workspace_id,
                    session.coverage_version_id,
                    version.content_hash,
                    repaired_items,
                )
            expected_hash = version.content_hash if version else ""
            cs.confirm_version(session.workspace_id, session.coverage_version_id, expected_hash)

            self._generate_dag_plan(session)
        except Exception as exc:
            if session.failed_stage != ResearchSessionStatus.DAG_PLAN_GENERATING.value:
                session.status = ResearchSessionStatus.FAILED.value
                session.failed_stage = ResearchSessionStatus.COVERAGE_PLAN_CONFIRMING.value
                session.error_code = "COVERAGE_CONFIRM_FAILED"
                session.error_message = str(exc)[:500]
                self._repo.update(session)
            raise

        return self._repo.get(session.research_session_id) or session

    def update_dag_plan(self, session: ResearchSession, tasks: list[dict]) -> ResearchSession:
        if session.status != ResearchSessionStatus.DAG_PLAN_REVIEW.value:
            raise invalid_stage_for_action("update DAG plan", session.status)

        if session.dag_plan_draft:
            updates_by_id = {
                str(t.get("task_id") or ""): t
                for t in tasks
                if str(t.get("task_id") or "")
            }
            new_tasks = []
            for existing in session.dag_plan_draft.tasks:
                update = updates_by_id.get(existing.task_id, {})
                new_tasks.append(
                    existing.model_copy(
                        update={
                            "title": update.get("title", existing.title),
                            "description": update.get(
                                "description",
                                existing.description,
                            ),
                            "expected_output": update.get(
                                "expected_output",
                                existing.expected_output,
                            ),
                            "priority": update.get("priority", existing.priority),
                        }
                    )
                )
            session.dag_plan_draft.tasks = new_tasks
            self._repo.update(session)
            WorkspaceActivityEventRepository(self._db_path).record(
                workspace_id=session.workspace_id,
                event_type="dag_plan_edited",
                item_type="research_session",
                item_id=session.research_session_id,
                parent_id=session.research_session_id,
                title="DAG plan edited",
                status=session.status,
                target_url=f"/workspaces/{session.workspace_id}/research/{session.research_session_id}",
                metadata={
                    "research_session_id": session.research_session_id,
                    "dag_plan_id": session.dag_plan_draft.plan_id,
                    "task_count": len(session.dag_plan_draft.tasks),
                },
            )

        return self._repo.get(session.research_session_id) or session

    def confirm_dag_plan(self, session: ResearchSession) -> ResearchSession:
        if session.status != ResearchSessionStatus.DAG_PLAN_REVIEW.value:
            raise invalid_stage_for_action("confirm DAG plan", session.status)

        session.status = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
        session.current_stage = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
        self._repo.update(session)

        self._start_run_from_confirmed_dag_plan(session)

        return self._repo.get(session.research_session_id) or session

    def cancel_session(self, session: ResearchSession) -> ResearchSession:
        cancellable = {
            ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value,
            ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value,
            ResearchSessionStatus.DAG_PLAN_GENERATING.value,
            ResearchSessionStatus.DAG_PLAN_REVIEW.value,
        }
        if session.status not in cancellable:
            raise session_not_cancellable(session.status)

        session.status = ResearchSessionStatus.CANCELLED.value
        session.completed_at = _now_iso()
        self._repo.update(session)
        return session

    def retry_session(self, session: ResearchSession) -> ResearchSession:
        if session.status != ResearchSessionStatus.FAILED.value:
            from open_deep_research_app.research_flow.domain.errors import session_not_retryable
            raise session_not_retryable(session.status)

        failed_stage = session.failed_stage or ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
        session.error_code = None
        session.error_message = None
        session.failed_stage = None

        if failed_stage == ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value:
            session.status = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
            session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
            self._repo.update(session)
            self._generate_coverage_plan(session)
        elif failed_stage == ResearchSessionStatus.COVERAGE_PLAN_CONFIRMING.value:
            session.status = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
            session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
            self._repo.update(session)
            self.confirm_coverage_plan(session)
        elif failed_stage == ResearchSessionStatus.DAG_PLAN_GENERATING.value:
            self._generate_dag_plan(session)
        elif failed_stage == ResearchSessionStatus.DAG_PLAN_CONFIRMING.value:
            session.status = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
            session.current_stage = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
            self._repo.update(session)
            self._start_run_from_confirmed_dag_plan(session)
        elif failed_stage == ResearchSessionStatus.RESEARCH_RUNNING.value:
            self._retry_research_run(session)
        elif failed_stage == ResearchSessionStatus.REPORT_GENERATING.value:
            self._retry_report_generation(session)
        else:
            session.status = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
            session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_GENERATING.value
            self._repo.update(session)
            self._generate_coverage_plan(session)

        return self._repo.get(session.research_session_id) or session

    def reopen_coverage_plan(self, session: ResearchSession) -> ResearchSession:
        if session.status != ResearchSessionStatus.FAILED.value:
            raise invalid_stage_for_action("reopen coverage plan", session.status)
        if session.failed_stage != ResearchSessionStatus.DAG_PLAN_GENERATING.value:
            raise invalid_stage_for_action("reopen coverage plan", session.failed_stage or session.status)
        if not session.coverage_plan_id or not session.coverage_version_id or not session.plan_version_id:
            raise invalid_stage_for_action("reopen coverage plan", "missing coverage plan")

        cov_repo = CoveragePlanRepository(self._db_path)
        plan_repo = ResearchPlanRepository(self._db_path)
        cs = CoveragePlanService(cov_repo, plan_repo)

        coverage_version = cov_repo.get_version(session.workspace_id, session.coverage_version_id)
        if not coverage_version:
            raise invalid_stage_for_action("reopen coverage plan", "missing coverage version")

        if coverage_version.status.value == "draft":
            draft_version = coverage_version
        else:
            items_data = []
            for item in coverage_version.items:
                item_data = item.model_dump(mode="json")
                item_data.pop("coverage_item_id", None)
                items_data.append(item_data)
            draft_version = cs.create_new_version(
                session.workspace_id,
                session.coverage_plan_id,
                session.plan_version_id,
                items_data,
                based_on_version_id=session.coverage_version_id,
            )

        session.coverage_version_id = draft_version.coverage_version_id
        session.status = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
        session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
        session.coverage_plan_review_deadline_at = _iso_after(session.coverage_plan_review_seconds)
        session.dag_plan_review_deadline_at = None
        session.dag_plan_draft = None
        session.failed_stage = None
        session.error_code = None
        session.error_message = None
        session.retryable = True
        self._repo.update(session)
        return self._repo.get(session.research_session_id) or session

    def _retry_research_run(self, session: ResearchSession) -> None:
        if not session.research_run_id:
            raise invalid_stage_for_action("retry research run", "missing research run")

        service = ResearchRunService(
            run_repo=ResearchRunRepository(self._db_path),
            attempt_repo=ResearchAttemptRepository(self._db_path),
            event_repo=ResearchEventRepository(self._db_path),
            artifact_repo=ResearchArtifactRepository(self._db_path),
            snapshot_repo=SnapshotRepository(self._db_path),
            path_resolver=RunPathResolver(get_workspace_root()),
            access_guard=WorkspaceAccessGuard(WorkspaceRepository(self._db_path)),
        )
        run = service.retry_run(session.research_run_id)
        session.status = ResearchSessionStatus.RESEARCH_RUNNING.value
        session.current_stage = ResearchSessionStatus.RESEARCH_RUNNING.value
        session.research_run_id = run.research_run_id
        session.failed_stage = None
        session.error_code = None
        session.error_message = None
        self._repo.update(session)

    def _retry_report_generation(self, session: ResearchSession) -> None:
        if not session.report_version_id:
            self._trigger_report_generation(session)
            return

        rv_repo = ReportVersionRepository(self._db_path)
        report_version = rv_repo.get(session.report_version_id)
        if report_version is None or report_version.workspace_id != session.workspace_id:
            raise invalid_stage_for_action("retry report generation", "missing report version")

        if report_version.status == ReportVersionStatus.failed:
            reset = rv_repo.reset_failed_to_queued(session.report_version_id)
            if reset is None:
                raise invalid_stage_for_action("retry report generation", "report version not failed")

        session.status = ResearchSessionStatus.REPORT_GENERATING.value
        session.current_stage = ResearchSessionStatus.REPORT_GENERATING.value
        session.failed_stage = None
        session.error_code = None
        session.error_message = None
        self._repo.update(session)
        self._materialize_report_direct(session.workspace_id, session.report_version_id)

    def process_expired_coverage_reviews(self) -> int:
        sessions = self._repo.find_expired_coverage_reviews()
        count = 0
        for s in sessions:
            try:
                self.confirm_coverage_plan(s)
                count += 1
            except Exception as exc:
                logger.warning("Auto-confirm coverage failed for %s: %s", s.research_session_id, exc)
        return count

    def process_expired_dag_reviews(self) -> int:
        sessions = self._repo.find_expired_dag_reviews()
        count = 0
        for s in sessions:
            try:
                self.confirm_dag_plan(s)
                count += 1
            except Exception as exc:
                logger.warning("Auto-confirm DAG failed for %s: %s", s.research_session_id, exc)
        return count

    def process_completed_runs(self) -> int:
        sessions = self._repo.find_research_running()
        count = 0
        for s in sessions:
            if not s.research_run_id:
                continue
            run_status = self._get_run_status(s.workspace_id, s.research_run_id)
            if run_status == "completed":
                self._trigger_report_generation(s)
                count += 1
            elif run_status == "failed":
                s.status = ResearchSessionStatus.FAILED.value
                s.failed_stage = ResearchSessionStatus.RESEARCH_RUNNING.value
                s.error_code = "RUN_FAILED"
                s.error_message = "Research run failed"
                self._repo.update(s)
        return count

    def process_completed_reports(self) -> int:
        sessions = self._repo.find_report_generating()
        count = 0
        for s in sessions:
            if not s.report_version_id:
                continue
            report_status = self._get_report_status(s.workspace_id, s.report_version_id)
            if report_status in ("completed", "succeeded"):
                s.status = ResearchSessionStatus.REPORT_PROCESSING.value
                s.current_stage = ResearchSessionStatus.REPORT_PROCESSING.value
                self._repo.update(s)
                count += 1
            elif report_status == "failed":
                s.status = ResearchSessionStatus.FAILED.value
                s.failed_stage = ResearchSessionStatus.REPORT_GENERATING.value
                s.error_code = "REPORT_GENERATION_FAILED"
                s.error_message = "Report generation failed"
                self._repo.update(s)
        return count

    def _generate_coverage_plan(self, session: ResearchSession) -> None:
        plan_repo = ResearchPlanRepository(self._db_path)
        ws_repo = WorkspaceRepository(self._db_path)

        brief_model = _session_model_for_route(session, "research_brief_writer")
        brief_config = Configuration(research_model=brief_model)
        try:
            research_brief = self._generate_langgraph_research_brief(
                session,
                brief_config,
            )
        except Exception as exc:
            logger.warning("LangGraph research brief generation failed: %s", exc)
            raise coverage_plan_generation_failed(f"research brief generation failed: {exc}") from exc

        coverage_model = _session_model_for_route(session, "coverage_planner")
        coverage_config = Configuration(research_model=coverage_model)
        core_coverage_plan = _run_coroutine_sync(
            generate_core_coverage_plan(
                research_brief=research_brief,
                configurable=coverage_config,
                config={"configurable": coverage_config.model_dump()},
            )
        )

        plan_content = self._research_plan_from_core_coverage(
            session,
            research_brief,
            core_coverage_plan,
        )

        ps = ResearchPlanService(plan_repo, ws_repo)
        plan_version = ps.create_plan(
            session.workspace_id,
            plan_content,
            generation_method=GenerationMethod.llm_draft,
            generation_metadata={
                "source": "research_flow_orchestrator",
                "route": "langgraph_research_brief",
                "model": brief_model,
                "llm_called": True,
                "research_brief_chars": len(research_brief),
                "key_question_count": len(plan_content.key_questions),
            },
        )
        ps.confirm_version(
            session.workspace_id,
            plan_version.plan_version_id,
            plan_version.content_hash,
        )

        session.plan_id = plan_version.research_plan_id
        session.plan_version_id = plan_version.plan_version_id

        coverage_items_data = self._product_coverage_items_from_core_plan(
            core_coverage_plan
        )
        if not coverage_items_data:
            raise coverage_plan_generation_failed("Core coverage planner returned no valid coverage items")

        cov_repo = CoveragePlanRepository(self._db_path)
        cs = CoveragePlanService(cov_repo, plan_repo)
        coverage_version = cs.create_coverage_plan(
            session.workspace_id,
            plan_version.research_plan_id,
            plan_version.plan_version_id,
            coverage_items_data,
            generation_method=GenerationMethod.llm_draft,
            generation_metadata={
                "source": "agentx_core_coverage_planner",
                "route": "coverage_planner",
                "model": coverage_model,
                "llm_called": not core_coverage_plan.planning_rationale.startswith("Fallback coverage plan"),
                "core_plan_id": core_coverage_plan.plan_id,
                "core_item_count": len(core_coverage_plan.coverage_items),
                "research_brief_chars": len(research_brief),
                "fallback": core_coverage_plan.planning_rationale.startswith("Fallback coverage plan"),
            },
        )

        session.coverage_plan_id = coverage_version.coverage_plan_id
        session.coverage_version_id = coverage_version.coverage_version_id
        session.status = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
        session.current_stage = ResearchSessionStatus.COVERAGE_PLAN_REVIEW.value
        session.coverage_plan_review_deadline_at = _iso_after(session.coverage_plan_review_seconds)
        self._repo.update(session)

    def _generate_langgraph_research_brief(
        self,
        session: ResearchSession,
        configurable: Configuration,
    ) -> str:
        from open_deep_research.deep_researcher import write_research_brief

        command = _run_coroutine_sync(
            write_research_brief(
                {"messages": [HumanMessage(content=session.question)]},
                {"configurable": configurable.model_dump()},
            )
        )
        update = getattr(command, "update", {}) or {}
        research_brief = update.get("research_brief")
        if not isinstance(research_brief, str) or not research_brief.strip():
            raise ValueError("LangGraph write_research_brief returned no research_brief")
        return research_brief.strip()

    def _research_plan_from_core_coverage(
        self,
        session: ResearchSession,
        research_brief: str,
        core_plan: CoreCoveragePlan,
    ) -> ResearchPlanContent:
        depth = session.depth if session.depth in {"overview", "standard", "deep"} else "deep"
        key_questions: list[KeyResearchQuestion] = []
        seen_keys: set[str] = set()
        for index, item in enumerate(core_plan.coverage_items):
            key = self._stable_key(item.semantic_key or item.coverage_id or f"coverage_{index + 1}")
            if key in seen_keys:
                key = f"{key}_{index + 1}"
            seen_keys.add(key)
            priority = CoveragePriority.required if item.is_required else CoveragePriority.high
            if item.priority.value == "medium":
                priority = CoveragePriority.medium
            elif item.priority.value == "low":
                priority = CoveragePriority.optional
            key_questions.append(
                KeyResearchQuestion(
                    key=key,
                    question=item.description,
                    priority=priority,
                    rationale=item.rationale,
                )
            )

        if not key_questions:
            key_questions = [
                KeyResearchQuestion(
                    key="main_question",
                    question=session.question,
                    priority=CoveragePriority.required,
                )
            ]

        return ResearchPlanContent(
            title=f"Research: {session.question[:80]}",
            research_question=session.question,
            objective=research_brief,
            background=core_plan.planning_rationale,
            scope=ResearchScope(depth=depth),
            exclusions=[],
            key_questions=key_questions,
            constraints=ResearchConstraints(),
            source_policy=SourcePolicy(allow_external_search=session.allow_external_search),
            output_requirements=OutputRequirements(),
            assumptions=[],
            clarifications=[],
        )

    def _product_coverage_items_from_core_plan(
        self,
        core_plan: CoreCoveragePlan,
    ) -> list[dict]:
        items: list[dict] = []
        seen_keys: set[str] = set()
        for index, item in enumerate(core_plan.coverage_items):
            key = self._stable_key(item.semantic_key or item.coverage_id or f"coverage_{index + 1}")
            if key in seen_keys:
                key = f"{key}_{index + 1}"
            seen_keys.add(key)
            priority = "required" if item.is_required else "high"
            if item.priority.value == "medium":
                priority = "medium"
            elif item.priority.value == "low":
                priority = "optional"
            items.append(
                {
                    "item_key": key,
                    "title": item.title or item.description[:96],
                    "description": item.description,
                    "rationale": item.rationale,
                    "category": item.category,
                    "priority": priority,
                    "acceptance_criteria": item.acceptance_criteria
                    or self._default_acceptance_criteria(item.description),
                    "required_source_families": item.required_source_families,
                    "minimum_evidence_count": item.minimum_evidence_count or 1,
                    "dependencies": [self._stable_key(dep) for dep in item.dependencies],
                    "related_key_question_keys": item.related_key_question_keys or [key],
                    "expected_output": item.expected_output,
                    "display_order": index,
                }
            )
        return items

    @staticmethod
    def _default_acceptance_criteria(description: str) -> list[str]:
        target = str(description or "the coverage requirement").strip()
        if len(target) > 140:
            target = f"{target[:137].rstrip()}..."
        return [
            f"Find evidence that directly addresses: {target}",
            "Include enough source context for the writer to cite and verify the finding.",
        ]

    @classmethod
    def _coverage_items_need_contract_repair(cls, items: list) -> bool:
        return any(not getattr(item, "acceptance_criteria", None) for item in items)

    @classmethod
    def _repair_coverage_item_contract_fields(cls, items: list) -> list[dict]:
        repaired: list[dict] = []
        for item in items:
            data = item.model_dump(mode="json")
            if not data.get("acceptance_criteria"):
                data["acceptance_criteria"] = cls._default_acceptance_criteria(
                    data.get("description", "")
                )
            repaired.append(data)
        return repaired

    @staticmethod
    def _stable_key(value: str) -> str:
        key = re.sub(r"[^a-zA-Z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
        return key or "coverage_item"

    def _generate_dag_plan(self, session: ResearchSession) -> None:
        session.status = ResearchSessionStatus.DAG_PLAN_GENERATING.value
        session.current_stage = ResearchSessionStatus.DAG_PLAN_GENERATING.value
        self._repo.update(session)

        try:
            cov_repo = CoveragePlanRepository(self._db_path)
            cov_version = cov_repo.get_version(session.workspace_id, session.coverage_version_id)
            if not cov_version:
                raise dag_plan_generation_failed("Coverage version not found")

            coverage_items = cov_version.items if cov_version.items else []
            tasks = self._generate_dag_tasks_with_llm(session, coverage_items)

            session.dag_plan_draft = DAGPlanDraft(
                plan_id=f"dag_{session.research_session_id[:8]}",
                title=f"DAG Plan: {session.question[:60]}",
                tasks=tasks,
            )
            session.status = ResearchSessionStatus.DAG_PLAN_REVIEW.value
            session.current_stage = ResearchSessionStatus.DAG_PLAN_REVIEW.value
            session.dag_plan_review_deadline_at = _iso_after(session.dag_plan_review_seconds)
            self._repo.update(session)
        except Exception as exc:
            logger.error("DAG plan generation failed: %s", exc)
            session.status = ResearchSessionStatus.FAILED.value
            session.failed_stage = ResearchSessionStatus.DAG_PLAN_GENERATING.value
            session.error_code = "DAG_PLAN_GENERATION_FAILED"
            session.error_message = str(exc)[:500]
            session.retryable = True
            self._repo.update(session)
            raise

    def _generate_dag_tasks_with_llm(self, session: ResearchSession, coverage_items: list) -> list[DAGTaskDraft]:
        from open_deep_research.dag.planner import generate_dag_plan as engine_generate_dag
        from open_deep_research_app.research_control.infrastructure.agentx_coverage_adapter import (
            AgentXCoverageAdapter,
        )
        from open_deep_research_app.research_control.infrastructure.repositories import (
            CoveragePlanRepository,
        )

        cov_repo = CoveragePlanRepository(self._db_path)
        cov_version = cov_repo.get_version(session.workspace_id, session.coverage_version_id)
        if not cov_version:
            raise dag_plan_generation_failed("Coverage version not found")

        adapter = AgentXCoverageAdapter()
        core_plan, adapter_diagnostics, _id_map = adapter.compile(cov_version)
        if adapter_diagnostics:
            logger.warning("Coverage adapter diagnostics: %s", adapter_diagnostics)

        llm_config = Configuration(
            research_model=_session_model_for_route(session, "dag_planner")
        )
        try:
            dag_plan = _run_coroutine_sync(
                engine_generate_dag(
                    research_brief=session.question,
                    configurable=llm_config,
                    coverage_plan=core_plan,
                    config={"configurable": llm_config.model_dump()},
                )
            )
            logger.info("LLM DAG plan generated %d tasks, planning_rationale=%s", len(dag_plan.tasks), dag_plan.planning_rationale[:50] if dag_plan.planning_rationale else "(empty)")
            tasks = []
            for t in dag_plan.tasks:
                tasks.append(DAGTaskDraft(
                    task_id=t.task_id,
                    title=t.title,
                    description=t.objective or t.title,
                    task_type=t.task_type,
                    depends_on=t.dependencies,
                    expected_output=t.expected_output.summary if t.expected_output else "",
                    priority=t.priority,
                    coverage_ids=t.coverage_ids or [],
                    preferred_source_families=t.preferred_source_families or [],
                    objective=t.objective or "",
                ))
            return tasks
        except Exception as exc:
            logger.warning("LLM DAG plan generation failed: %s", exc)
            raise dag_plan_generation_failed(str(exc)) from exc

    def _start_run_from_confirmed_dag_plan(self, session: ResearchSession) -> None:
        self._ensure_dag_plan_draft_valid(session)
        try:
            self._compile_and_start_run(session)
        except Exception as exc:
            session.status = ResearchSessionStatus.FAILED.value
            session.failed_stage = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
            session.error_code = "RUN_START_FAILED"
            session.error_message = str(exc)[:500]
            session.retryable = True
            self._repo.update(session)
            raise

    def _ensure_dag_plan_draft_valid(self, session: ResearchSession) -> None:
        draft = session.dag_plan_draft
        if draft is None:
            return

        errors: list[str] = []
        task_ids: set[str] = set()
        for index, task in enumerate(draft.tasks, start=1):
            task_id = task.task_id.strip()
            if not task_id:
                errors.append(f"task #{index} missing task_id")
                continue
            if task_id in task_ids:
                errors.append(f"duplicate task_id {task_id}")
            task_ids.add(task_id)
            if not task.expected_output.strip():
                errors.append(f"Task {task_id} missing expected_output")

        for index, task in enumerate(draft.tasks, start=1):
            task_label = task.task_id.strip() or f"task #{index}"
            for dependency in task.depends_on:
                dependency_id = dependency.strip()
                if not dependency_id:
                    errors.append(f"Task {task_label} depends_on contains blank reference")
                elif dependency_id not in task_ids:
                    errors.append(f"Task {task_label} depends_on missing task {dependency_id}")

        if not errors:
            return

        error = dag_plan_validation_failed("; ".join(errors))
        session.status = ResearchSessionStatus.FAILED.value
        session.failed_stage = ResearchSessionStatus.DAG_PLAN_CONFIRMING.value
        session.error_code = error.code
        session.error_message = error.message[:500]
        session.retryable = True
        self._repo.update(session)
        raise error

    def _create_run_scoped_settings_version(
        self,
        session: ResearchSession,
        settings_repo: WorkspaceSettingsVersionRepository,
    ) -> str:
        active = settings_repo.get_active_for_workspace(session.workspace_id)
        if active:
            settings = WorkspaceSettingsPayload(**(active.get("settings") or {}))
            versions = settings_repo.list_for_workspace(session.workspace_id)
            version = max([int(v.get("version") or 0) for v in versions] or [0]) + 1
        else:
            settings = WorkspaceSettingsPayload()
            version = 1

        settings.research_defaults.depth = session.depth
        settings.research_defaults.review_mode = session.review_mode
        settings.research_defaults.source_scope = session.source_scope
        settings.research_defaults.model_matrix = session.model_matrix
        settings.research_defaults.research_profile = None
        settings.research_defaults.verifier_mode = None

        settings_version_id = uuid7_str()
        settings_repo.create(
            settings_version_id=settings_version_id,
            workspace_id=session.workspace_id,
            version=version,
            settings=settings,
            created_at=_now_iso(),
            activated_at=None,
        )
        return settings_version_id

    def _compile_and_start_run(self, session: ResearchSession) -> None:
        session.status = ResearchSessionStatus.RESEARCH_RUN_STARTING.value
        session.current_stage = ResearchSessionStatus.RESEARCH_RUN_STARTING.value
        self._repo.update(session)

        settings_repo = WorkspaceSettingsVersionRepository(self._db_path)
        sv_id = self._create_run_scoped_settings_version(session, settings_repo)

        body = {
            "plan_version_id": session.plan_version_id,
            "coverage_version_id": session.coverage_version_id,
            "settings_version_id": sv_id,
            "source_scope_mode": session.source_scope_mode,
        }
        if session.source_scope_mode == "explicit":
            body["explicit_source_ids"] = session.selected_workspace_source_ids

        snapshot = self._compile_snapshot_direct(
            workspace_id=session.workspace_id,
            plan_version_id=str(body["plan_version_id"] or ""),
            coverage_version_id=str(body["coverage_version_id"] or ""),
            settings_version_id=str(body["settings_version_id"] or ""),
            source_scope_mode=str(body["source_scope_mode"] or "all_ready"),
            explicit_source_ids=body.get("explicit_source_ids"),
        )
        session.snapshot_id = snapshot.snapshot_id
        if not session.snapshot_id:
            raise snapshot_compile_failed("Snapshot compiler did not return snapshot_id")

        session.status = ResearchSessionStatus.RESEARCH_RUN_STARTING.value
        self._repo.update(session)

        run = self._create_run_direct(
            workspace_id=session.workspace_id,
            snapshot_id=session.snapshot_id,
        )
        session.research_run_id = run.research_run_id
        if not session.research_run_id:
            raise run_start_failed("Run service did not return research_run_id")

        session.status = ResearchSessionStatus.RESEARCH_RUNNING.value
        session.current_stage = ResearchSessionStatus.RESEARCH_RUNNING.value
        self._repo.update(session)

    def _trigger_report_generation(self, session: ResearchSession) -> None:
        session.status = ResearchSessionStatus.REPORT_GENERATING.value
        session.current_stage = ResearchSessionStatus.REPORT_GENERATING.value
        self._repo.update(session)

        try:
            report_version = self._create_report_version_direct(
                root_run_id=str(session.research_run_id or ""),
                result_set_run_ids=[str(session.research_run_id or "")],
            )
            rv_id = report_version.report_version_id
            if rv_id:
                session.report_version_id = rv_id
                self._materialize_report_direct(session.workspace_id, rv_id)
            self._repo.update(session)
        except Exception as exc:
            logger.error("Report generation trigger failed: %s", exc)
            session.status = ResearchSessionStatus.FAILED.value
            session.failed_stage = ResearchSessionStatus.REPORT_GENERATING.value
            session.error_code = "REPORT_GENERATION_FAILED"
            session.error_message = str(exc)[:500]
            self._repo.update(session)

    def _get_run_status(self, workspace_id: str, run_id: str) -> str | None:
        run = ResearchRunRepository(self._db_path).get(run_id)
        if run is None or run.workspace_id != workspace_id:
            return None
        return run.status.value if hasattr(run.status, "value") else str(run.status)

    def _get_report_status(self, workspace_id: str, report_version_id: str) -> str | None:
        rv = ReportVersionRepository(self._db_path).get(report_version_id)
        if rv is None or rv.workspace_id != workspace_id:
            return None
        return rv.status.value if hasattr(rv.status, "value") else str(rv.status)

    def _compile_snapshot_direct(
        self,
        *,
        workspace_id: str,
        plan_version_id: str,
        coverage_version_id: str,
        settings_version_id: str,
        source_scope_mode: str,
        explicit_source_ids: list[str] | None,
    ):
        WorkspaceAccessGuard(
            WorkspaceRepository(self._db_path)
        ).require_mutable_workspace(workspace_id)
        compiler = ResearchInputCompiler(
            plan_repo=ResearchPlanRepository(self._db_path),
            coverage_repo=CoveragePlanRepository(self._db_path),
            snapshot_repo=SnapshotRepository(self._db_path),
            settings_repo=WorkspaceSettingsVersionRepository(self._db_path),
            source_repo=WorkspaceSourceRepository(self._db_path),
        )
        return compiler.compile(
            workspace_id=workspace_id,
            plan_version_id=plan_version_id,
            coverage_version_id=coverage_version_id,
            settings_version_id=settings_version_id,
            source_scope_mode=source_scope_mode,
            explicit_source_ids=explicit_source_ids,
        )

    def _create_run_direct(self, *, workspace_id: str, snapshot_id: str):
        service = ResearchRunService(
            run_repo=ResearchRunRepository(self._db_path),
            attempt_repo=ResearchAttemptRepository(self._db_path),
            event_repo=ResearchEventRepository(self._db_path),
            artifact_repo=ResearchArtifactRepository(self._db_path),
            snapshot_repo=SnapshotRepository(self._db_path),
            path_resolver=RunPathResolver(get_workspace_root()),
            access_guard=WorkspaceAccessGuard(WorkspaceRepository(self._db_path)),
        )
        return service.create_run(
            workspace_id=workspace_id,
            snapshot_id=snapshot_id,
            idempotency_key=f"research-flow:{workspace_id}:{snapshot_id}",
        )

    def _create_report_version_direct(
        self,
        *,
        root_run_id: str,
        result_set_run_ids: list[str],
        parent_report_version_id: str | None = None,
    ) -> ReportVersion:
        run_repo = ResearchRunRepository(self._db_path)
        root_run = run_repo.get(root_run_id)
        if root_run is None:
            raise run_start_failed("Root research run not found")

        run_ids = list(dict.fromkeys(result_set_run_ids))
        if root_run_id not in run_ids:
            run_ids = [root_run_id] + run_ids

        attempts: dict[str, str] = {}
        roles: dict[str, str] = {}
        for run_id in run_ids:
            run = run_repo.get(run_id)
            if run is None or run.workspace_id != root_run.workspace_id:
                raise run_start_failed(f"Research run not found: {run_id}")
            if run.current_attempt_id:
                attempts[run_id] = run.current_attempt_id
            roles[run_id] = "root" if run_id == root_run_id else "coverage_rerun"

        checksum = calculate_source_set_checksum(run_ids, attempts, roles)
        rv_repo = ReportVersionRepository(self._db_path)
        existing = rv_repo.get_by_checksum(root_run_id, checksum)
        if existing is not None:
            return existing

        latest = rv_repo.get_latest(root_run_id)
        version_number = (latest.version_number + 1) if latest else 1
        now = datetime.now(UTC)
        report_version = ReportVersion(
            report_version_id=uuid7_str(),
            workspace_id=root_run.workspace_id,
            root_run_id=root_run_id,
            version_number=version_number,
            parent_report_version_id=parent_report_version_id,
            status=ReportVersionStatus.queued,
            source_set_checksum=checksum,
            created_at=now,
            updated_at=now,
        )
        saved = rv_repo.create(report_version)

        source_repo = ReportVersionSourceRepository(self._db_path)
        for index, run_id in enumerate(run_ids):
            source = ReportVersionSource(
                report_version_source_id=uuid7_str(),
                report_version_id=saved.report_version_id,
                research_run_id=run_id,
                attempt_id=attempts.get(run_id, ""),
                source_role=SourceRole.root if run_id == root_run_id else SourceRole.coverage_rerun,
                selection_order=index,
                include_evidence=True,
                include_trace=(run_id == root_run_id),
                created_at=now,
            )
            source_repo.create(source)

        return saved

    def _materialize_report_direct(
        self,
        workspace_id: str,
        report_version_id: str,
    ) -> ReportVersion:
        WorkspaceAccessGuard(
            WorkspaceRepository(self._db_path)
        ).require_mutable_workspace(workspace_id)
        service = ReportVersionService(
            rv_repo=ReportVersionRepository(self._db_path),
            rv_source_repo=ReportVersionSourceRepository(self._db_path),
        )
        report_version = service.get_report_version(report_version_id)
        if report_version.workspace_id != workspace_id:
            raise run_start_failed("Report version not found in workspace")
        generation_service = ReportGenerationService(
            rv_repo=ReportVersionRepository(self._db_path),
            writer_adapter=CompositeReportWriterAdapter(self._db_path),
            db_path=self._db_path,
        )
        return _run_coroutine_sync(generation_service.generate_report(report_version_id))

    @staticmethod
    def _validate_coverage_items(draft_items: list) -> list[dict]:
        validated = []
        for i, item in enumerate(draft_items):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            validated.append({
                "item_key": item.get("item_key") or f"coverage_{i}",
                "title": title,
                "description": str(item.get("description") or title),
                "category": str(item.get("category") or "background").lower(),
                "priority": str(item.get("priority") or "required").lower(),
                "acceptance_criteria": (
                    item.get("acceptance_criteria")
                    if isinstance(item.get("acceptance_criteria"), list)
                    else [str(item.get("acceptance_criteria", "Evidence found"))]
                ),
                "required_source_families": (
                    item.get("required_source_families")
                    if isinstance(item.get("required_source_families"), list) and item.get("required_source_families")
                    else ["web"]
                ),
                "minimum_evidence_count": int(item.get("minimum_evidence_count") or 1),
                "display_order": i,
                "related_key_question_keys": (
                    item.get("related_key_question_keys")
                    if isinstance(item.get("related_key_question_keys"), list)
                    else ["q0"]
                ),
            })
        return validated

    @staticmethod
    def _merge_coverage_item_contract_fields(current_items: list, incoming_items: list[dict]) -> list[dict]:
        by_id = {
            str(getattr(item, "coverage_item_id", "") or ""): item
            for item in current_items
            if getattr(item, "coverage_item_id", None)
        }
        by_key = {
            str(getattr(item, "item_key", "") or ""): item
            for item in current_items
            if getattr(item, "item_key", None)
        }
        protected_fields = {
            "acceptance_criteria",
            "required_source_families",
            "minimum_evidence_count",
            "dependencies",
            "related_key_question_keys",
            "expected_output",
            "notes",
            "display_order",
        }

        merged: list[dict] = []
        for raw in incoming_items:
            item_data = dict(raw)
            existing = by_id.get(str(item_data.get("coverage_item_id") or ""))
            if existing is None:
                existing = by_key.get(str(item_data.get("item_key") or ""))
            if existing is None:
                merged.append(item_data)
                continue

            existing_data = existing.model_dump(mode="json")
            for field in protected_fields:
                if field not in item_data or item_data[field] in (None, [], ""):
                    item_data[field] = existing_data.get(field)
            merged.append(item_data)
        return merged


def _iso_after(seconds: int) -> str:
    from datetime import timedelta
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()
