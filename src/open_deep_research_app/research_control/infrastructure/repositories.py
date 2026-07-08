"""Phase 4 repositories for research plans, coverage plans, and snapshots."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_control.domain.canonical import (
    calculate_coverage_content_hash,
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
    CoveragePlanStatus,
    CoverageVersionStatus,
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageItem,
    CoveragePlan,
    CoveragePlanVersion,
    ResearchInputSnapshot,
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
    SourcePolicySnapshot,
    SourceScopeSnapshot,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _json_dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _json_load(text: str):
    return json.loads(text) if text else {}


def _row_to_research_plan(row: dict) -> ResearchPlan:
    return ResearchPlan(
        research_plan_id=row["research_plan_id"],
        workspace_id=row["workspace_id"],
        title=row["title"],
        status=ResearchPlanStatus(row["status"]),
        latest_version_id=row["latest_version_id"],
        current_confirmed_version_id=row["current_confirmed_version_id"],
        latest_version_number=row["latest_version_number"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_plan_version(row: dict) -> ResearchPlanVersion:
    content = ResearchPlanContent(**_json_load(row["content_json"]))
    return ResearchPlanVersion(
        plan_version_id=row["plan_version_id"],
        research_plan_id=row["research_plan_id"],
        workspace_id=row["workspace_id"],
        version_number=row["version_number"],
        status=PlanVersionStatus(row["status"]),
        content=content,
        content_hash=row["content_hash"],
        based_on_version_id=row["based_on_version_id"],
        created_from_message_id=row["created_from_message_id"],
        generation_method=GenerationMethod(row["generation_method"]),
        generation_metadata=_json_load(row["generation_metadata_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        confirmed_at=(
            datetime.fromisoformat(row["confirmed_at"])
            if row["confirmed_at"]
            else None
        ),
    )


class ResearchPlanRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create_plan_with_version(
        self,
        plan: ResearchPlan,
        version: ResearchPlanVersion,
    ) -> tuple[ResearchPlan, ResearchPlanVersion]:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_plans (research_plan_id, workspace_id, title,
                   status, latest_version_id, current_confirmed_version_id,
                   latest_version_number, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    plan.research_plan_id,
                    plan.workspace_id,
                    plan.title,
                    plan.status.value,
                    version.plan_version_id,
                    None,
                    version.version_number,
                    plan.created_at.isoformat(),
                    plan.updated_at.isoformat(),
                ),
            )
            conn.execute(
                """INSERT INTO research_plan_versions
                   (plan_version_id, research_plan_id, workspace_id, version_number,
                    status, content_json, content_hash, based_on_version_id,
                    created_from_message_id, generation_method,
                    generation_metadata_json, created_at, updated_at, confirmed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    version.plan_version_id,
                    plan.research_plan_id,
                    plan.workspace_id,
                    version.version_number,
                    version.status.value,
                    _json_dump(version.content.model_dump(mode="json")),
                    version.content_hash,
                    version.based_on_version_id,
                    version.created_from_message_id,
                    version.generation_method.value,
                    _json_dump(version.generation_metadata),
                    version.created_at.isoformat(),
                    version.updated_at.isoformat(),
                    version.confirmed_at.isoformat() if version.confirmed_at else None,
                ),
            )
            conn.commit()
        return (
            self.get_plan(plan.workspace_id, plan.research_plan_id),
            self.get_version(plan.workspace_id, version.plan_version_id),
        )

    def get_plan(
        self,
        workspace_id: str,
        research_plan_id: str,
    ) -> ResearchPlan | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_plans
                   WHERE research_plan_id = ? AND workspace_id = ?""",
                (research_plan_id, workspace_id),
            ).fetchone()
        return _row_to_research_plan(dict(row)) if row else None

    def get_version(
        self,
        workspace_id: str | None,
        plan_version_id: str,
    ) -> ResearchPlanVersion | None:
        with get_connection(self._db_path) as conn:
            if workspace_id is not None:
                row = conn.execute(
                    """SELECT * FROM research_plan_versions
                       WHERE plan_version_id = ? AND workspace_id = ?""",
                    (plan_version_id, workspace_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM research_plan_versions
                       WHERE plan_version_id = ?""",
                    (plan_version_id,),
                ).fetchone()
        return _row_to_plan_version(dict(row)) if row else None

    def get_current_draft(
        self,
        research_plan_id: str,
    ) -> ResearchPlanVersion | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_plan_versions
                   WHERE research_plan_id = ? AND status = 'draft'""",
                (research_plan_id,),
            ).fetchone()
        return _row_to_plan_version(dict(row)) if row else None

    def list_plans(self, workspace_id: str) -> list[ResearchPlan]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_plans
                   WHERE workspace_id = ?
                   ORDER BY updated_at DESC""",
                (workspace_id,),
            ).fetchall()
        return [_row_to_research_plan(dict(r)) for r in rows]

    def list_versions(
        self,
        research_plan_id: str,
    ) -> list[ResearchPlanVersion]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_plan_versions
                   WHERE research_plan_id = ?
                   ORDER BY version_number DESC""",
                (research_plan_id,),
            ).fetchall()
        return [_row_to_plan_version(dict(r)) for r in rows]

    def replace_draft_content(
        self,
        plan_version_id: str,
        expected_content_hash: str,
        new_content: ResearchPlanContent,
        new_content_hash: str,
        updated_at: datetime,
    ) -> ResearchPlanVersion:
        with get_connection(self._db_path) as conn:
            cur = conn.execute(
                """UPDATE research_plan_versions
                   SET content_json = ?, content_hash = ?, updated_at = ?
                   WHERE plan_version_id = ?
                     AND status = 'draft'
                     AND content_hash = ?""",
                (
                    _json_dump(new_content.model_dump(mode="json")),
                    new_content_hash,
                    updated_at.isoformat(),
                    plan_version_id,
                    expected_content_hash,
                ),
            )
            if cur.rowcount == 0:
                row = conn.execute(
                    "SELECT * FROM research_plan_versions WHERE plan_version_id = ?",
                    (plan_version_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("PLAN_VERSION_NOT_FOUND")
                row_dict = dict(row)
                if row_dict["status"] != "draft":
                    raise ValueError("PLAN_VERSION_NOT_DRAFT")
                raise ValueError("PLAN_VERSION_CONFLICT")
            conn.commit()
        return self.get_version(None, plan_version_id)

    def create_new_version(
        self,
        research_plan_id: str,
        workspace_id: str,
        content: ResearchPlanContent,
        based_on_version_id: str,
        generation_method: GenerationMethod,
    ) -> ResearchPlanVersion:
        with get_connection(self._db_path) as conn:
            existing_draft = conn.execute(
                """SELECT plan_version_id FROM research_plan_versions
                   WHERE research_plan_id = ? AND status = 'draft'""",
                (research_plan_id,),
            ).fetchone()
            if existing_draft:
                raise ValueError("PLAN_DRAFT_ALREADY_EXISTS")

            row = conn.execute(
                "SELECT latest_version_number FROM research_plans WHERE research_plan_id = ?",
                (research_plan_id,),
            ).fetchone()
            if row is None:
                raise ValueError("RESEARCH_PLAN_NOT_FOUND")
            next_num = row["latest_version_number"] + 1

            now = _utc_now()
            version_id = uuid7_str()
            content_hash = calculate_plan_content_hash(content)

            conn.execute(
                """INSERT INTO research_plan_versions
                   (plan_version_id, research_plan_id, workspace_id, version_number,
                    status, content_json, content_hash, based_on_version_id,
                    generation_method, generation_metadata_json,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    version_id,
                    research_plan_id,
                    workspace_id,
                    next_num,
                    PlanVersionStatus.draft.value,
                    _json_dump(content.model_dump(mode="json")),
                    content_hash,
                    based_on_version_id,
                    generation_method.value,
                    "{}",
                    now,
                    now,
                ),
            )
            conn.execute(
                """UPDATE research_plans
                   SET latest_version_id = ?, latest_version_number = ?, updated_at = ?
                   WHERE research_plan_id = ?""",
                (version_id, next_num, now, research_plan_id),
            )
            conn.commit()

        version = self.get_version(workspace_id, version_id)
        if version is None:
            raise ValueError("PLAN_VERSION_NOT_FOUND")
        return version

    def confirm_version(
        self,
        plan_version_id: str,
    ) -> ResearchPlanVersion:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM research_plan_versions WHERE plan_version_id = ?",
                (plan_version_id,),
            ).fetchone()
            if row is None:
                raise ValueError("PLAN_VERSION_NOT_FOUND")
            if row["status"] != "draft":
                raise ValueError("PLAN_VERSION_NOT_DRAFT")

            now = _utc_now()

            conn.execute(
                """UPDATE research_plan_versions
                   SET status = ?
                   WHERE research_plan_id = ?
                     AND status = 'confirmed'""",
                (PlanVersionStatus.superseded.value, row["research_plan_id"]),
            )
            conn.execute(
                """UPDATE research_plan_versions
                   SET status = ?, confirmed_at = ?, updated_at = ?
                   WHERE plan_version_id = ?""",
                (PlanVersionStatus.confirmed.value, now, now, plan_version_id),
            )
            conn.execute(
                """UPDATE research_plans
                   SET current_confirmed_version_id = ?, updated_at = ?
                   WHERE research_plan_id = ?""",
                (plan_version_id, now, row["research_plan_id"]),
            )

            conn.execute(
                """UPDATE coverage_plan_versions
                   SET status = ?
                   WHERE research_plan_id = ?
                     AND status IN ('draft', 'confirmed')""",
                (CoverageVersionStatus.stale.value, row["research_plan_id"]),
            )
            conn.execute(
                """UPDATE coverage_plans
                   SET current_confirmed_version_id = NULL, updated_at = ?
                   WHERE research_plan_id = ?""",
                (now, row["research_plan_id"]),
            )

            conn.commit()

        return self.get_version(row["workspace_id"], plan_version_id)

    def archive_plan(self, research_plan_id: str) -> None:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE research_plans
                   SET status = ?, updated_at = ?
                   WHERE research_plan_id = ?""",
                (ResearchPlanStatus.archived.value, now, research_plan_id),
            )
            conn.commit()

    def plan_version_exists(self, plan_version_id: str) -> bool:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM research_plan_versions WHERE plan_version_id = ?",
                (plan_version_id,),
            ).fetchone()
        return row is not None


class CoveragePlanRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create_plan_with_version(
        self,
        coverage_plan: CoveragePlan,
        version: CoveragePlanVersion,
    ) -> tuple[CoveragePlan, CoveragePlanVersion]:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO coverage_plans
                   (coverage_plan_id, workspace_id, research_plan_id, status,
                    latest_version_id, current_confirmed_version_id,
                    latest_version_number, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    coverage_plan.coverage_plan_id,
                    coverage_plan.workspace_id,
                    coverage_plan.research_plan_id,
                    coverage_plan.status.value,
                    version.coverage_version_id,
                    None,
                    version.version_number,
                    coverage_plan.created_at.isoformat(),
                    coverage_plan.updated_at.isoformat(),
                ),
            )
            self._insert_version(conn, version)
            self._insert_items(conn, version.coverage_version_id, version.items)
            conn.commit()
        return (
            self.get_plan(coverage_plan.workspace_id, coverage_plan.coverage_plan_id),
            self.get_version(coverage_plan.workspace_id, version.coverage_version_id),
        )

    def get_plan(
        self,
        workspace_id: str,
        coverage_plan_id: str,
    ) -> CoveragePlan | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM coverage_plans
                   WHERE coverage_plan_id = ? AND workspace_id = ?""",
                (coverage_plan_id, workspace_id),
            ).fetchone()
        if row is None:
            return None
        r = dict(row)
        return CoveragePlan(
            coverage_plan_id=r["coverage_plan_id"],
            workspace_id=r["workspace_id"],
            research_plan_id=r["research_plan_id"],
            status=CoveragePlanStatus(r["status"]),
            latest_version_id=r["latest_version_id"],
            current_confirmed_version_id=r["current_confirmed_version_id"],
            latest_version_number=r["latest_version_number"],
            created_at=datetime.fromisoformat(r["created_at"]),
            updated_at=datetime.fromisoformat(r["updated_at"]),
        )

    def get_plan_by_research_plan(
        self,
        workspace_id: str,
        research_plan_id: str,
    ) -> CoveragePlan | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM coverage_plans
                   WHERE research_plan_id = ? AND workspace_id = ?""",
                (research_plan_id, workspace_id),
            ).fetchone()
        if row is None:
            return None
        r = dict(row)
        return CoveragePlan(
            coverage_plan_id=r["coverage_plan_id"],
            workspace_id=r["workspace_id"],
            research_plan_id=r["research_plan_id"],
            status=CoveragePlanStatus(r["status"]),
            latest_version_id=r["latest_version_id"],
            current_confirmed_version_id=r["current_confirmed_version_id"],
            latest_version_number=r["latest_version_number"],
            created_at=datetime.fromisoformat(r["created_at"]),
            updated_at=datetime.fromisoformat(r["updated_at"]),
        )

    def get_version(
        self,
        workspace_id: str | None,
        coverage_version_id: str,
    ) -> CoveragePlanVersion | None:
        with get_connection(self._db_path) as conn:
            if workspace_id is not None:
                row = conn.execute(
                    """SELECT * FROM coverage_plan_versions
                       WHERE coverage_version_id = ? AND workspace_id = ?""",
                    (coverage_version_id, workspace_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM coverage_plan_versions
                       WHERE coverage_version_id = ?""",
                    (coverage_version_id,),
                ).fetchone()
        if row is None:
            return None
        items = self._get_items(conn, coverage_version_id)
        r = dict(row)
        return CoveragePlanVersion(
            coverage_version_id=r["coverage_version_id"],
            coverage_plan_id=r["coverage_plan_id"],
            workspace_id=r["workspace_id"],
            research_plan_id=r["research_plan_id"],
            plan_version_id=r["plan_version_id"],
            version_number=r["version_number"],
            status=CoverageVersionStatus(r["status"]),
            items=items,
            content_hash=r["content_hash"],
            based_on_version_id=r["based_on_version_id"],
            generation_method=GenerationMethod(r["generation_method"]),
            generation_metadata=_json_load(r["generation_metadata_json"]),
            created_at=datetime.fromisoformat(r["created_at"]),
            updated_at=datetime.fromisoformat(r["updated_at"]),
            confirmed_at=(
                datetime.fromisoformat(r["confirmed_at"])
                if r["confirmed_at"]
                else None
            ),
        )

    def get_current_draft(
        self,
        coverage_plan_id: str,
    ) -> CoveragePlanVersion | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM coverage_plan_versions
                   WHERE coverage_plan_id = ? AND status = 'draft'""",
                (coverage_plan_id,),
            ).fetchone()
        if row is None:
            return None
        return self.get_version(dict(row)["workspace_id"], dict(row)["coverage_version_id"])

    def list_versions(
        self,
        coverage_plan_id: str,
    ) -> list[CoveragePlanVersion]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT coverage_version_id, workspace_id
                   FROM coverage_plan_versions
                   WHERE coverage_plan_id = ?
                   ORDER BY version_number DESC""",
                (coverage_plan_id,),
            ).fetchall()
        result = []
        for row in rows:
            v = self.get_version(dict(row)["workspace_id"], dict(row)["coverage_version_id"])
            if v:
                result.append(v)
        return result

    def create_new_version(
        self,
        coverage_plan_id: str,
        workspace_id: str,
        research_plan_id: str,
        plan_version_id: str,
        items: list[CoverageItem],
        based_on_version_id: str | None = None,
        generation_method: GenerationMethod = GenerationMethod.manual,
        generation_metadata: dict | None = None,
    ) -> CoveragePlanVersion:
        with get_connection(self._db_path) as conn:
            existing_draft = conn.execute(
                """SELECT coverage_version_id FROM coverage_plan_versions
                   WHERE coverage_plan_id = ? AND status = 'draft'""",
                (coverage_plan_id,),
            ).fetchone()
            if existing_draft:
                raise ValueError("COVERAGE_DRAFT_ALREADY_EXISTS")

            row = conn.execute(
                "SELECT latest_version_number FROM coverage_plans WHERE coverage_plan_id = ?",
                (coverage_plan_id,),
            ).fetchone()
            if row is None:
                raise ValueError("COVERAGE_PLAN_NOT_FOUND")
            next_num = row["latest_version_number"] + 1

            now = _utc_now()
            version_id = uuid7_str()
            content_hash = calculate_coverage_content_hash(items)

            conn.execute(
                """INSERT INTO coverage_plan_versions
                   (coverage_version_id, coverage_plan_id, workspace_id,
                    research_plan_id, plan_version_id, version_number,
                    status, content_hash, based_on_version_id,
                    generation_method, generation_metadata_json,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    version_id,
                    coverage_plan_id,
                    workspace_id,
                    research_plan_id,
                    plan_version_id,
                    next_num,
                    CoverageVersionStatus.draft.value,
                    content_hash,
                    based_on_version_id,
                    generation_method.value,
                    _json_dump(generation_metadata or {}),
                    now,
                    now,
                ),
            )
            self._insert_items(conn, version_id, items)
            conn.execute(
                """UPDATE coverage_plans
                   SET latest_version_id = ?, latest_version_number = ?, updated_at = ?
                   WHERE coverage_plan_id = ?""",
                (version_id, next_num, now, coverage_plan_id),
            )
            conn.commit()

        return self.get_version(workspace_id, version_id)

    def replace_draft_items(
        self,
        coverage_version_id: str,
        expected_content_hash: str,
        items: list[CoverageItem],
    ) -> CoveragePlanVersion:
        new_hash = calculate_coverage_content_hash(items)
        with get_connection(self._db_path) as conn:
            cur = conn.execute(
                """UPDATE coverage_plan_versions
                   SET content_hash = ?, updated_at = ?
                   WHERE coverage_version_id = ?
                     AND status = 'draft'
                     AND content_hash = ?""",
                (new_hash, _utc_now(), coverage_version_id, expected_content_hash),
            )
            if cur.rowcount == 0:
                row = conn.execute(
                    "SELECT * FROM coverage_plan_versions WHERE coverage_version_id = ?",
                    (coverage_version_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("COVERAGE_VERSION_NOT_FOUND")
                row_dict = dict(row)
                if row_dict["status"] != "draft":
                    raise ValueError("COVERAGE_VERSION_NOT_DRAFT")
                raise ValueError("COVERAGE_VERSION_CONFLICT")

            conn.execute(
                "DELETE FROM coverage_items WHERE coverage_version_id = ?",
                (coverage_version_id,),
            )
            self._insert_items(conn, coverage_version_id, items)
            conn.commit()

        return self.get_version(None, coverage_version_id)

    def confirm_version(
        self,
        coverage_version_id: str,
    ) -> CoveragePlanVersion:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM coverage_plan_versions WHERE coverage_version_id = ?",
                (coverage_version_id,),
            ).fetchone()
            if row is None:
                raise ValueError("COVERAGE_VERSION_NOT_FOUND")
            if row["status"] != "draft":
                raise ValueError("COVERAGE_VERSION_NOT_DRAFT")

            now = _utc_now()

            conn.execute(
                """UPDATE coverage_plan_versions
                   SET status = ?
                   WHERE coverage_plan_id = ?
                     AND status = 'confirmed'""",
                (
                    CoverageVersionStatus.superseded.value,
                    row["coverage_plan_id"],
                ),
            )
            conn.execute(
                """UPDATE coverage_plan_versions
                   SET status = ?, confirmed_at = ?, updated_at = ?
                   WHERE coverage_version_id = ?""",
                (
                    CoverageVersionStatus.confirmed.value,
                    now,
                    now,
                    coverage_version_id,
                ),
            )
            conn.execute(
                """UPDATE coverage_plans
                   SET current_confirmed_version_id = ?, updated_at = ?
                   WHERE coverage_plan_id = ?""",
                (coverage_version_id, now, row["coverage_plan_id"]),
            )
            conn.commit()

        return self.get_version(row["workspace_id"], coverage_version_id)

    def _insert_version(self, conn, version: CoveragePlanVersion):
        conn.execute(
            """INSERT INTO coverage_plan_versions
               (coverage_version_id, coverage_plan_id, workspace_id,
                research_plan_id, plan_version_id, version_number,
                status, content_hash, based_on_version_id,
                generation_method, generation_metadata_json,
                created_at, updated_at, confirmed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                version.coverage_version_id,
                version.coverage_plan_id,
                version.workspace_id,
                version.research_plan_id,
                version.plan_version_id,
                version.version_number,
                version.status.value,
                version.content_hash,
                version.based_on_version_id,
                version.generation_method.value,
                _json_dump(version.generation_metadata),
                version.created_at.isoformat(),
                version.updated_at.isoformat(),
                version.confirmed_at.isoformat() if version.confirmed_at else None,
            ),
        )

    def _insert_items(self, conn, coverage_version_id: str, items: list[CoverageItem]):
        for item in items:
            conn.execute(
                """INSERT INTO coverage_items
                   (coverage_item_id, coverage_version_id, item_key, title,
                    description, rationale, category, priority,
                    acceptance_criteria_json, required_source_families_json,
                    minimum_evidence_count, dependencies_json,
                    related_key_question_keys_json, expected_output, notes,
                    display_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    item.coverage_item_id,
                    coverage_version_id,
                    item.item_key,
                    item.title,
                    item.description,
                    item.rationale,
                    item.category.value,
                    item.priority.value,
                    _json_dump(item.acceptance_criteria),
                    _json_dump(item.required_source_families),
                    item.minimum_evidence_count,
                    _json_dump(item.dependencies),
                    _json_dump(item.related_key_question_keys),
                    item.expected_output,
                    item.notes,
                    item.display_order,
                ),
            )

    def _get_items(self, conn, coverage_version_id: str) -> list[CoverageItem]:
        rows = conn.execute(
            """SELECT * FROM coverage_items
               WHERE coverage_version_id = ?
               ORDER BY display_order""",
            (coverage_version_id,),
        ).fetchall()
        items = []
        for row in rows:
            r = dict(row)
            items.append(CoverageItem(
                coverage_item_id=r["coverage_item_id"],
                item_key=r["item_key"],
                title=r["title"],
                description=r["description"],
                rationale=r["rationale"],
                category=r["category"],
                priority=r["priority"],
                acceptance_criteria=_json_load(r["acceptance_criteria_json"]),
                required_source_families=_json_load(r["required_source_families_json"]),
                minimum_evidence_count=r["minimum_evidence_count"],
                dependencies=_json_load(r["dependencies_json"]),
                related_key_question_keys=_json_load(r["related_key_question_keys_json"]),
                expected_output=r["expected_output"],
                notes=r["notes"],
                display_order=r["display_order"],
            ))
        return items


class SnapshotRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, snapshot: ResearchInputSnapshot) -> ResearchInputSnapshot:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_input_snapshots
                   (snapshot_id, schema_version, compiler_version, workspace_id,
                    research_plan_id, plan_version_id, plan_content_hash,
                    coverage_plan_id, coverage_version_id, coverage_content_hash,
                    settings_version_id, source_scope_json, source_policy_json,
                    research_brief_override, coverage_plan_override_json,
                    coverage_dependency_order_json, compile_diagnostics_json,
                    checksum, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    snapshot.snapshot_id,
                    snapshot.schema_version,
                    snapshot.compiler_version,
                    snapshot.workspace_id,
                    snapshot.research_plan_id,
                    snapshot.plan_version_id,
                    snapshot.plan_content_hash,
                    snapshot.coverage_plan_id,
                    snapshot.coverage_version_id,
                    snapshot.coverage_content_hash,
                    snapshot.settings_version_id,
                    _json_dump(snapshot.source_scope.model_dump(mode="json")),
                    _json_dump(snapshot.source_policy.model_dump(mode="json")),
                    snapshot.research_brief_override,
                    _json_dump(snapshot.coverage_plan_override),
                    _json_dump(snapshot.coverage_dependency_order),
                    _json_dump([
                        d.model_dump(mode="json") for d in snapshot.compile_diagnostics
                    ]),
                    snapshot.checksum,
                    snapshot.created_at.isoformat(),
                ),
            )
            conn.commit()
        return snapshot

    def get_by_checksum(
        self,
        workspace_id: str,
        checksum: str,
    ) -> ResearchInputSnapshot | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_input_snapshots
                   WHERE workspace_id = ? AND checksum = ?""",
                (workspace_id, checksum),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_snapshot(dict(row))

    def get(
        self,
        workspace_id: str,
        snapshot_id: str,
    ) -> ResearchInputSnapshot | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_input_snapshots
                   WHERE snapshot_id = ? AND workspace_id = ?""",
                (snapshot_id, workspace_id),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_snapshot(dict(row))

    def list_by_workspace(
        self,
        workspace_id: str,
    ) -> list[ResearchInputSnapshot]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_input_snapshots
                   WHERE workspace_id = ?
                   ORDER BY created_at DESC""",
                (workspace_id,),
            ).fetchall()
        return [self._row_to_snapshot(dict(r)) for r in rows]

    def _row_to_snapshot(self, r: dict) -> ResearchInputSnapshot:
        source_scope = SourceScopeSnapshot(**_json_load(r["source_scope_json"]))
        source_policy_raw = r.get("source_policy_json")
        source_policy = (
            SourcePolicySnapshot(**_json_load(source_policy_raw))
            if source_policy_raw
            else SourcePolicySnapshot()
        )
        compile_diagnostics = [
            self._diag_from_dict(d)
            for d in _json_load(r["compile_diagnostics_json"])
        ]
        return ResearchInputSnapshot(
            snapshot_id=r["snapshot_id"],
            schema_version=r["schema_version"],
            compiler_version=r["compiler_version"],
            workspace_id=r["workspace_id"],
            research_plan_id=r["research_plan_id"],
            plan_version_id=r["plan_version_id"],
            plan_content_hash=r["plan_content_hash"],
            coverage_plan_id=r["coverage_plan_id"],
            coverage_version_id=r["coverage_version_id"],
            coverage_content_hash=r["coverage_content_hash"],
            settings_version_id=r["settings_version_id"],
            source_scope=source_scope,
            source_policy=source_policy,
            research_brief_override=r["research_brief_override"],
            coverage_plan_override=_json_load(r["coverage_plan_override_json"]),
            coverage_dependency_order=_json_load(r["coverage_dependency_order_json"]),
            compile_diagnostics=compile_diagnostics,
            checksum=r["checksum"],
            created_at=datetime.fromisoformat(r["created_at"]),
        )

    @staticmethod
    def _diag_from_dict(d: dict):
        from open_deep_research_app.research_control.domain.models import (
            CompileDiagnostic as CD,
        )
        return CD(**d)
