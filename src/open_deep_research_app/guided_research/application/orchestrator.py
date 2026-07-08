"""Guided Research Orchestrator — simplified: coverage → dag → review → run."""

from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime, timedelta

from open_deep_research.configuration import Configuration
from open_deep_research_app.guided_research.domain.enums import GuidedResearchStatus
from open_deep_research_app.guided_research.domain.models import GuidedResearchSession
from open_deep_research_app.guided_research.repository import GuidedResearchSessionRepository
from open_deep_research_app.model_routes.workspace import (
    resolve_workspace_model_route,
)

logger = logging.getLogger(__name__)


class GuidedResearchOrchestrator:
    def __init__(self, db_path: str | None = None):
        self._repo = GuidedResearchSessionRepository(db_path)
        self._db_path = db_path

    def start_session(self, session: GuidedResearchSession) -> GuidedResearchSession:
        session.status = GuidedResearchStatus.GENERATING_COVERAGE
        self._repo.create(session)
        self._repo.update(session)
        self._generate_coverage_and_dag(session)
        return session

    def confirm_now(self, session: GuidedResearchSession) -> GuidedResearchSession:
        if session.status != GuidedResearchStatus.COVERAGE_REVIEW:
            return session
        return self._confirm_and_start(session)

    def cancel_session(self, session: GuidedResearchSession) -> GuidedResearchSession:
        session.status = GuidedResearchStatus.CANCELLED
        self._repo.update(session)
        return session

    def process_expired_reviews(self) -> int:
        sessions = self._repo.find_expired_reviews()
        count = 0
        for s in sessions:
            try:
                if s.status == GuidedResearchStatus.COVERAGE_REVIEW and s.auto_confirm:
                    self._confirm_and_start(s)
                    count += 1
            except Exception as exc:
                logger.error("Auto-confirm failed for %s: %s", s.session_id, exc)
        return count

    def process_completed_runs(self) -> int:
        import sqlite3
        count = 0
        try:
            conn = sqlite3.connect(self._db_path or "data/app.db")
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM guided_research_sessions WHERE status='run_started'"
            ).fetchall()
            conn.close()
        except Exception:
            return 0
        for row in rows:
            try:
                run_id = row["research_run_id"]
                if not run_id:
                    continue
                conn2 = sqlite3.connect(self._db_path or "data/app.db")
                conn2.row_factory = sqlite3.Row
                r = conn2.execute(
                    "SELECT research_run_id FROM research_runs WHERE research_run_id=? AND status='completed'",
                    (run_id,),
                ).fetchone()
                conn2.close()
                if not r:
                    continue
                session = self._repo.get(row["session_id"])
                if not session:
                    continue
                self._generate_report(session)
                count += 1
            except Exception as exc:
                logger.error("Auto-report failed: %s", exc)
        return count

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _generate_coverage_and_dag(self, session: GuidedResearchSession) -> None:
        from open_deep_research_app.research_control.application.coverage_service import (
            CoveragePlanService,
        )
        from open_deep_research_app.research_control.application.plan_service import (
            ResearchPlanService,
        )
        from open_deep_research_app.research_control.domain.models import (
            KeyResearchQuestion,
            OutputRequirements,
            ResearchConstraints,
            ResearchPlanContent,
            ResearchScope,
            SourcePolicy,
        )
        from open_deep_research_app.research_control.infrastructure.repositories import (
            CoveragePlanRepository,
            ResearchPlanRepository,
        )
        from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

        plan_repo = ResearchPlanRepository(self._db_path)
        cov_repo = CoveragePlanRepository(self._db_path)

        try:
            # 1. Create and confirm a research plan (internal, not user-visible)
            ps = ResearchPlanService(plan_repo=plan_repo)
            content = ResearchPlanContent(
                title=f"Research: {session.question[:80]}",
                research_question=session.question,
                objective=session.question,
                scope=ResearchScope(depth="standard"),
                exclusions=[],
                key_questions=[KeyResearchQuestion(key="q0", question=session.question, priority="required")],
                constraints=ResearchConstraints(),
                source_policy=SourcePolicy(allow_external_search=session.allow_external_search),
                output_requirements=OutputRequirements(),
                assumptions=[],
                clarifications=[],
            )
            version = ps.create_plan(workspace_id=session.workspace_id, content=content)
            plan_id = version.research_plan_id
            plan_vid = version.plan_version_id
            session.plan_version_id = plan_vid
            ps.confirm_version(
                workspace_id=session.workspace_id,
                plan_version_id=plan_vid,
                expected_content_hash=version.content_hash,
            )

            # 2. Generate coverage items via LLM
            cs = CoveragePlanService(plan_repo=plan_repo, coverage_repo=cov_repo)
            try:
                llm_config = Configuration(
                    research_model=resolve_workspace_model_route(
                        workspace_id=session.workspace_id,
                        route="coverage_planner",
                        db_path=self._db_path,
                    )
                )
                draft_items, _gen_info = cs.generate_draft_preview(
                    workspace_id=session.workspace_id,
                    plan_version_id=plan_vid,
                    config={"configurable": llm_config.model_dump()},
                )
            except Exception as exc:
                logger.warning("LLM coverage generation failed, using fallback: %s", exc)
                draft_items = [
                    {"item_key": f"coverage_{i}", "title": f"Coverage: {session.question[:80]}",
                     "description": f"Research aspect {i+1} of: {session.question[:120]}",
                     "category": "background", "priority": "required",
                     "acceptance_criteria": ["Evidence found"],
                     "required_source_families": ["web"],
                     "minimum_evidence_count": 2, "display_order": i,
                     "related_key_question_keys": ["q0"]}
                    for i in range(3)
                ]
            # Filter invalid items and ensure minimum fields
            validated_items = []
            for i, item in enumerate(draft_items):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title") or "").strip()
                if not title:
                    continue
                validated_items.append({
                    "coverage_item_id": str(item.get("coverage_item_id") or uuid7_str()),
                    "item_key": str(item.get("item_key") or f"c{i}"),
                    "title": title,
                    "description": str(item.get("description") or " "),
                    "category": str(item.get("category") or "background"),
                    "priority": str(item.get("priority") or "required"),
                    "acceptance_criteria": item.get("acceptance_criteria") if isinstance(item.get("acceptance_criteria"), list) else [str(item.get("acceptance_criteria", "Evidence found"))],
                    "required_source_families": (item.get("required_source_families") if isinstance(item.get("required_source_families"), list) else ["web"]),
                    "minimum_evidence_count": int(item.get("minimum_evidence_count") or 1),
                    "display_order": i,
                    "related_key_question_keys": (item.get("related_key_question_keys") if isinstance(item.get("related_key_question_keys"), list) else ["q0"]),
                })
            items_data = validated_items
            if not items_data:
                items_data = [
                    {"coverage_item_id": uuid7_str(), "item_key": f"c{i}", "title": f"Coverage item {i+1}",
                     "description": f"Research: {session.question[:60]}",
                     "category": "background", "priority": "required",
                     "acceptance_criteria": ["Evidence found"],
                     "required_source_families": ["web"],
                     "minimum_evidence_count": 1, "display_order": i,
                     "related_key_question_keys": ["q0"]}
                    for i in range(3)
                ]

            # 3. Create coverage plan with LLM-generated items
            cs = CoveragePlanService(plan_repo=plan_repo, coverage_repo=cov_repo)
            cov_version = cs.create_coverage_plan(
                workspace_id=session.workspace_id,
                research_plan_id=plan_id,
                plan_version_id=plan_vid,
                items_data=items_data,
            )
            session.coverage_id = cov_version.coverage_plan_id
            session.coverage_version_id = cov_version.coverage_version_id

            # 3. Enter review stage
            session.status = GuidedResearchStatus.COVERAGE_REVIEW
            session.review_deadline_at = datetime.now() + timedelta(seconds=session.review_seconds)
            self._repo.update(session)
        except Exception as exc:
            session.status = GuidedResearchStatus.FAILED
            session.error_code = "GENERATION_FAILED"
            session.error_message = str(exc)
            self._repo.update(session)
            logger.exception("Generation failed for session %s", session.session_id)

    def _confirm_and_start(self, session: GuidedResearchSession) -> GuidedResearchSession:
        session.status = GuidedResearchStatus.CONFIRMING
        self._repo.update(session)
        try:
            from open_deep_research_app.research_control.application.coverage_service import (
                CoveragePlanService,
            )
            from open_deep_research_app.research_control.infrastructure.repositories import (
                CoveragePlanRepository,
                ResearchPlanRepository,
            )
            cs = CoveragePlanService(
                plan_repo=ResearchPlanRepository(self._db_path),
                coverage_repo=CoveragePlanRepository(self._db_path),
            )
            cs.confirm_version(
                workspace_id=session.workspace_id,
                coverage_version_id=session.coverage_version_id,
                expected_content_hash="",
            )
            self._compile_and_start(session)
        except Exception as exc:
            session.status = GuidedResearchStatus.FAILED
            session.error_code = "CONFIRM_FAILED"
            session.error_message = str(exc)
            self._repo.update(session)
        return session

    def _compile_and_start(self, session: GuidedResearchSession) -> None:
        B = "http://localhost:8000/api"
        ws = session.workspace_id

        def _api(method, path, body=None):
            url = f"{B}{path}"
            data = json.dumps(body).encode() if body else None
            req = urllib.request.Request(url, data=data, method=method,
                headers={"Content-Type": "application/json"} if data else {})
            r = urllib.request.urlopen(req, timeout=30)
            return json.loads(r.read())

        sv_id = ""
        try:
            from open_deep_research_app.workspace.infrastructure.repositories import (
                WorkspaceSettingsVersionRepository,
            )
            sr = WorkspaceSettingsVersionRepository(self._db_path)
            s = sr.get_active_for_workspace(ws)
            sv_id = s["settings_version_id"] if s else ""
        except Exception:
            pass

        snap = _api("POST", f"/workspaces/{ws}/research-input-snapshots", {
            "plan_version_id": session.plan_version_id or "",
            "coverage_version_id": session.coverage_version_id,
            "settings_version_id": sv_id,
        })
        session.snapshot_id = snap["snapshot_id"]
        session.status = GuidedResearchStatus.COMPILING_SNAPSHOT
        self._repo.update(session)

        run = _api("POST", f"/workspaces/{ws}/research-runs", {"snapshot_id": session.snapshot_id})
        session.research_run_id = run["research_run_id"]
        session.status = GuidedResearchStatus.RUN_STARTED
        session.completed_at = datetime.now()
        self._repo.update(session)

    def _generate_report(self, session: GuidedResearchSession) -> None:
        B = "http://localhost:8000/api"
        data = json.dumps({"result_set_run_ids": [session.research_run_id]}).encode()
        req = urllib.request.Request(
            f"{B}/workspaces/{session.workspace_id}/research-runs/{session.research_run_id}/report-versions",
            data=data, method="POST", headers={"Content-Type": "application/json"},
        )
        resp = urllib.request.urlopen(req, timeout=30)
        result = json.loads(resp.read())
        session.report_version_id = result.get("report_version_id")
        if session.report_version_id:
            mat = urllib.request.Request(
                f"{B}/workspaces/{session.workspace_id}/report-versions/{session.report_version_id}/materialize",
                method="POST",
            )
            urllib.request.urlopen(mat, timeout=30)
        session.status = GuidedResearchStatus.COMPLETED
        session.completed_at = datetime.now()
        self._repo.update(session)
        logger.info("Auto-generated report for session %s", session.session_id)
