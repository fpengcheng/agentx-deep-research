"""Tests for Phase 4 workspace isolation — research plans, coverage, and snapshots."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.canonical import (
    calculate_coverage_content_hash,
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory,
    CoveragePlanStatus,
    CoveragePriority,
    CoverageVersionStatus,
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageItem,
    CoveragePlan,
    CoveragePlanVersion,
    KeyResearchQuestion,
    ResearchInputSnapshot,
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
    ResearchScope,
    SourceScopeSnapshot,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
    SnapshotRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _now_iso():
    return datetime.now(UTC).isoformat()


def _setup_db(tmp_path: Path):
    """Create two workspaces A and B with research plans, coverage plans, and a snapshot."""

    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('ws-A', 'ws-A', 'Workspace A', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('ws-B', 'ws-B', 'Workspace B', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)

    def _make_plan_content(model_name: str) -> ResearchPlanContent:
        return ResearchPlanContent(
            title=f"Test Plan {model_name}",
            research_question=f"What is {model_name}?",
            objective=f"Understand {model_name}.",
            key_questions=[
                KeyResearchQuestion(
                    key=f"key_{model_name}",
                    question=f"Question about {model_name}?",
                    priority=CoveragePriority.required,
                ),
            ],
            scope=ResearchScope(depth="standard"),
        )

    def _make_coverage_items(*item_keys) -> list[CoverageItem]:
        items = []
        for idx, key in enumerate(item_keys):
            items.append(CoverageItem(
                coverage_item_id=f"ci-{key}",
                item_key=key,
                title=f"Item {key}",
                description=f"Description for {key}",
                category=CoverageCategory.background,
                priority=CoveragePriority.required if idx == 0 else CoveragePriority.high,
                acceptance_criteria=["Must cover"],
                display_order=idx,
            ))
        return items

    def _create_research_plan(workspace_id: str, plan_id: str, version_id: str,
                              model_name: str, confirmed: bool = True):
        content = _make_plan_content(model_name)
        status = PlanVersionStatus.confirmed if confirmed else PlanVersionStatus.draft
        plan = ResearchPlan(
            research_plan_id=plan_id,
            workspace_id=workspace_id,
            title=content.title,
            status=ResearchPlanStatus.active,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        version = ResearchPlanVersion(
            plan_version_id=version_id,
            research_plan_id=plan_id,
            workspace_id=workspace_id,
            version_number=1,
            status=status,
            content=content,
            content_hash=calculate_plan_content_hash(content),
            generation_method=GenerationMethod.manual,
            created_at=_utc_now(),
            updated_at=_utc_now(),
            confirmed_at=_utc_now() if confirmed else None,
        )
        plan_repo.create_plan_with_version(plan, version)
        return version

    def _create_coverage(workspace_id: str, research_plan_id: str,
                         plan_version_id: str, cp_id: str, cv_id: str,
                         item_key: str, confirmed: bool = True):
        items = _make_coverage_items(item_key)
        cov_plan = CoveragePlan(
            coverage_plan_id=cp_id,
            workspace_id=workspace_id,
            research_plan_id=research_plan_id,
            status=CoveragePlanStatus.active,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        cov_version = CoveragePlanVersion(
            coverage_version_id=cv_id,
            coverage_plan_id=cp_id,
            workspace_id=workspace_id,
            research_plan_id=research_plan_id,
            plan_version_id=plan_version_id,
            version_number=1,
            status=CoverageVersionStatus.confirmed if confirmed else CoverageVersionStatus.draft,
            items=items,
            content_hash=calculate_coverage_content_hash(items),
            generation_method=GenerationMethod.manual,
            created_at=_utc_now(),
            updated_at=_utc_now(),
            confirmed_at=_utc_now() if confirmed else None,
        )
        cov_repo.create_plan_with_version(cov_plan, cov_version)
        return cov_version

    def _create_snapshot(workspace_id: str, research_plan_id: str,
                         plan_version_id: str, coverage_plan_id: str,
                         coverage_version_id: str, plan_content_hash: str,
                         coverage_content_hash: str, snapshot_id: str):
        snapshot = ResearchInputSnapshot(
            snapshot_id=snapshot_id,
            schema_version="1.0",
            compiler_version="test-v1",
            workspace_id=workspace_id,
            research_plan_id=research_plan_id,
            plan_version_id=plan_version_id,
            plan_content_hash=plan_content_hash,
            coverage_plan_id=coverage_plan_id,
            coverage_version_id=coverage_version_id,
            coverage_content_hash=coverage_content_hash,
            settings_version_id="sv-default",
            source_scope=SourceScopeSnapshot(mode="all_ready", sources=[]),
            research_brief_override="Test brief.",
            coverage_plan_override={},
            coverage_dependency_order=[f"key_{workspace_id[-1]}"],
            compile_diagnostics=[],
            checksum=snapshot_id + "-checksum",
            created_at=_utc_now(),
        )
        snapshot_repo.create(snapshot)
        return snapshot

    # Workspace A data
    plan_a = _create_research_plan("ws-A", "rp-A", "pv-A", "Alpha")
    cov_a = _create_coverage(
        "ws-A", "rp-A", "pv-A", "cp-A", "cv-A", "key_Alpha"
    )
    _create_snapshot(
        "ws-A", "rp-A", "pv-A", "cp-A", "cv-A",
        plan_a.content_hash, cov_a.content_hash, "snap-A"
    )

    # Workspace B data
    plan_b = _create_research_plan("ws-B", "rp-B", "pv-B", "Beta")
    cov_b = _create_coverage(
        "ws-B", "rp-B", "pv-B", "cp-B", "cv-B", "key_Beta"
    )
    _create_snapshot(
        "ws-B", "rp-B", "pv-B", "cp-B", "cv-B",
        plan_b.content_hash, cov_b.content_hash, "snap-B"
    )

    return db_path, plan_repo, cov_repo, snapshot_repo


class TestPlanIsolation:
    def test_plan_from_a_not_accessible_from_b(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        plan_from_a = plan_repo.get_plan("ws-A", "rp-A")
        assert plan_from_a is not None
        assert plan_from_a.workspace_id == "ws-A"

        plan_cross = plan_repo.get_plan("ws-B", "rp-A")
        assert plan_cross is None

    def test_plan_version_from_a_not_accessible_from_b(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        version_from_a = plan_repo.get_version("ws-A", "pv-A")
        assert version_from_a is not None
        assert version_from_a.workspace_id == "ws-A"

        version_cross = plan_repo.get_version("ws-B", "pv-A")
        assert version_cross is None

    def test_plan_from_b_not_accessible_from_a(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        plan_from_b = plan_repo.get_plan("ws-B", "rp-B")
        assert plan_from_b is not None
        assert plan_from_b.workspace_id == "ws-B"

        plan_cross = plan_repo.get_plan("ws-A", "rp-B")
        assert plan_cross is None

    def test_list_plans_scoped_to_workspace(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        plans_a = plan_repo.list_plans("ws-A")
        assert len(plans_a) == 1
        assert plans_a[0].research_plan_id == "rp-A"

        plans_b = plan_repo.list_plans("ws-B")
        assert len(plans_b) == 1
        assert plans_b[0].research_plan_id == "rp-B"

    def test_list_plans_does_not_cross_pollinate(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        plans_a = plan_repo.list_plans("ws-A")
        plan_ids_a = {p.research_plan_id for p in plans_a}
        assert "rp-B" not in plan_ids_a

        plans_b = plan_repo.list_plans("ws-B")
        plan_ids_b = {p.research_plan_id for p in plans_b}
        assert "rp-A" not in plan_ids_b


class TestCoverageIsolation:
    def test_coverage_from_a_not_accessible_from_b(self, tmp_path):
        db_path, _, cov_repo, _ = _setup_db(tmp_path)

        cov_from_a = cov_repo.get_plan("ws-A", "cp-A")
        assert cov_from_a is not None
        assert cov_from_a.workspace_id == "ws-A"

        cov_cross = cov_repo.get_plan("ws-B", "cp-A")
        assert cov_cross is None

    def test_coverage_version_from_a_not_accessible_from_b(self, tmp_path):
        db_path, _, cov_repo, _ = _setup_db(tmp_path)

        version_from_a = cov_repo.get_version("ws-A", "cv-A")
        assert version_from_a is not None
        assert version_from_a.workspace_id == "ws-A"

        version_cross = cov_repo.get_version("ws-B", "cv-A")
        assert version_cross is None

    def test_coverage_from_b_not_accessible_from_a(self, tmp_path):
        db_path, _, cov_repo, _ = _setup_db(tmp_path)

        cov_from_b = cov_repo.get_plan("ws-B", "cp-B")
        assert cov_from_b is not None
        assert cov_from_b.workspace_id == "ws-B"

        cov_cross = cov_repo.get_plan("ws-A", "cp-B")
        assert cov_cross is None

    def test_coverage_by_research_plan_scoped_to_workspace(self, tmp_path):
        db_path, _, cov_repo, _ = _setup_db(tmp_path)

        cov_a = cov_repo.get_plan_by_research_plan("ws-A", "rp-A")
        assert cov_a is not None
        assert cov_a.coverage_plan_id == "cp-A"

        cov_b = cov_repo.get_plan_by_research_plan("ws-B", "rp-B")
        assert cov_b is not None
        assert cov_b.coverage_plan_id == "cp-B"

        cov_cross = cov_repo.get_plan_by_research_plan("ws-A", "rp-B")
        assert cov_cross is None


class TestSnapshotIsolation:
    def test_snapshot_from_a_not_listed_in_b(self, tmp_path):
        db_path, _, _, snapshot_repo = _setup_db(tmp_path)

        snapshots_a = snapshot_repo.list_by_workspace("ws-A")
        assert len(snapshots_a) == 1
        assert snapshots_a[0].snapshot_id == "snap-A"
        assert snapshots_a[0].workspace_id == "ws-A"

        snapshots_b = snapshot_repo.list_by_workspace("ws-B")
        assert len(snapshots_b) == 1
        assert snapshots_b[0].snapshot_id == "snap-B"
        assert snapshots_b[0].workspace_id == "ws-B"

    def test_snapshot_from_b_not_listed_in_a(self, tmp_path):
        db_path, _, _, snapshot_repo = _setup_db(tmp_path)

        snapshots_a = snapshot_repo.list_by_workspace("ws-A")
        snapshot_ids_a = {s.snapshot_id for s in snapshots_a}
        assert "snap-B" not in snapshot_ids_a

    def test_get_snapshot_requires_correct_workspace(self, tmp_path):
        db_path, _, _, snapshot_repo = _setup_db(tmp_path)

        snap_a = snapshot_repo.get("ws-A", "snap-A")
        assert snap_a is not None

        snap_a_from_b = snapshot_repo.get("ws-B", "snap-A")
        assert snap_a_from_b is None

    def test_get_by_checksum_is_workspace_scoped(self, tmp_path):
        db_path, _, _, snapshot_repo = _setup_db(tmp_path)

        snap_a = snapshot_repo.get_by_checksum("ws-A", "snap-A-checksum")
        assert snap_a is not None

        snap_b = snapshot_repo.get_by_checksum("ws-B", "snap-A-checksum")
        assert snap_b is None


class TestCrossWorkspaceAccessReturnsNone:
    def test_cross_workspace_plan_version_access_returns_none(self, tmp_path):
        db_path, plan_repo, _, _ = _setup_db(tmp_path)

        version = plan_repo.get_version("ws-B", "pv-A")
        assert version is None

    def test_cross_workspace_coverage_version_access_returns_none(self, tmp_path):
        db_path, _, cov_repo, _ = _setup_db(tmp_path)

        version = cov_repo.get_version("ws-A", "cv-B")
        assert version is None

    def test_each_workspace_data_is_fully_independent(self, tmp_path):
        db_path, plan_repo, cov_repo, snapshot_repo = _setup_db(tmp_path)

        assert plan_repo.get_plan("ws-A", "rp-A") is not None
        assert plan_repo.get_plan("ws-A", "rp-B") is None
        assert plan_repo.get_plan("ws-B", "rp-B") is not None
        assert plan_repo.get_plan("ws-B", "rp-A") is None

        assert plan_repo.get_version("ws-A", "pv-A") is not None
        assert plan_repo.get_version("ws-B", "pv-A") is None

        assert cov_repo.get_plan("ws-A", "cp-A") is not None
        assert cov_repo.get_plan("ws-B", "cp-A") is None
        assert cov_repo.get_plan("ws-A", "cp-B") is None
        assert cov_repo.get_plan("ws-B", "cp-B") is not None

        assert snapshot_repo.get("ws-A", "snap-A") is not None
        assert snapshot_repo.get("ws-B", "snap-A") is None
