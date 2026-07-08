"""Tests for transaction integrity in Phase 4 repositories."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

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
    ResearchConstraints,
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
    ResearchScope,
    SourcePolicy,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    from open_deep_research_app.db.app_db import get_connection
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


def _make_plan_content(**overrides) -> ResearchPlanContent:
    defaults = {
        "title": "Test Plan",
        "research_question": "What is the impact of X on Y?",
        "objective": "Assess the impact comprehensively.",
        "key_questions": [
            KeyResearchQuestion(
                key="impact",
                question="What is the impact?",
                priority=CoveragePriority.required,
            )
        ],
        "constraints": ResearchConstraints(),
        "scope": ResearchScope(),
    }
    defaults.update(overrides)
    return ResearchPlanContent(**defaults)


def _make_coverage_items() -> list[CoverageItem]:
    return [
        CoverageItem(
            coverage_item_id="ci1",
            item_key="bg1",
            title="Background",
            description="Background overview.",
            category=CoverageCategory.background,
            priority=CoveragePriority.required,
            acceptance_criteria=["C1"],
            display_order=0,
        )
    ]


# ---------------------------------------------------------------------------
# 1. Draft optimistic concurrency
# ---------------------------------------------------------------------------


def test_plan_draft_optimistic_concurrency(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)

    content = _make_plan_content(title="Original")
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.draft,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, version)

    new_content_a = _make_plan_content(title="Update A")
    new_hash_a = calculate_plan_content_hash(new_content_a)

    repo.replace_draft_content(
        plan_version_id="pv1",
        expected_content_hash=content_hash,
        new_content=new_content_a,
        new_content_hash=new_hash_a,
        updated_at=_utc_now(),
    )

    new_content_b = _make_plan_content(title="Update B")
    new_hash_b = calculate_plan_content_hash(new_content_b)

    with pytest.raises(ValueError, match="PLAN_VERSION_CONFLICT"):
        repo.replace_draft_content(
            plan_version_id="pv1",
            expected_content_hash=content_hash,
            new_content=new_content_b,
            new_content_hash=new_hash_b,
            updated_at=_utc_now(),
        )

    current = repo.get_version("w1", "pv1")
    assert current.content.title == "Update A"


def test_coverage_draft_optimistic_concurrency(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    original_items = _make_coverage_items()
    orig_hash = calculate_coverage_content_hash(original_items)

    cov_plan = CoveragePlan(
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    cv = CoveragePlanVersion(
        coverage_version_id="cv1",
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        plan_version_id="pv1",
        version_number=1,
        status=CoverageVersionStatus.draft,
        items=original_items,
        content_hash=orig_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    coverage_repo.create_plan_with_version(cov_plan, cv)

    items_a = [
        CoverageItem(
            coverage_item_id="ci2",
            item_key="bg2",
            title="Update A",
            description="Updated A.",
            category=CoverageCategory.background,
            priority=CoveragePriority.required,
            acceptance_criteria=["C2"],
            display_order=1,
        )
    ]

    coverage_repo.replace_draft_items(
        coverage_version_id="cv1",
        expected_content_hash=orig_hash,
        items=items_a,
    )

    items_b = [
        CoverageItem(
            coverage_item_id="ci3",
            item_key="bg3",
            title="Update B",
            description="Updated B.",
            category=CoverageCategory.background,
            priority=CoveragePriority.required,
            acceptance_criteria=["C3"],
            display_order=2,
        )
    ]

    with pytest.raises(ValueError, match="COVERAGE_VERSION_CONFLICT"):
        coverage_repo.replace_draft_items(
            coverage_version_id="cv1",
            expected_content_hash=orig_hash,
            items=items_b,
        )

    current = coverage_repo.get_version("w1", "cv1")
    assert len(current.items) == 1
    assert current.items[0].title == "Update A"


# ---------------------------------------------------------------------------
# 2. Confirm Plan rollback (validation failure preserves old state)
# ---------------------------------------------------------------------------


def test_confirm_plan_validation_failure_preserves_draft(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)

    content = _make_plan_content(
        source_policy=SourcePolicy(
            required_source_families=["web"],
            excluded_source_families=["web"],
        ),
    )
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.draft,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, version)

    from open_deep_research_app.research_control.application.plan_service import (
        ResearchPlanService,
    )
    service = ResearchPlanService(plan_repo=repo)

    from open_deep_research_app.core.errors import AppError

    with pytest.raises(AppError):
        service.confirm_version(
            workspace_id="w1",
            plan_version_id="pv1",
            expected_content_hash=content_hash,
        )

    v_after = repo.get_version("w1", "pv1")
    assert v_after.status == PlanVersionStatus.draft
    assert v_after.confirmed_at is None

    plan_after = repo.get_plan("w1", "rp1")
    assert plan_after.current_confirmed_version_id is None


# ---------------------------------------------------------------------------
# 3. Coverage items atomic replacement (failure preserves old items)
# ---------------------------------------------------------------------------


def test_coverage_items_atomic_replacement_preserves_on_wrong_hash(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    original_items = _make_coverage_items()
    orig_hash = calculate_coverage_content_hash(original_items)

    cov_plan = CoveragePlan(
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    cv = CoveragePlanVersion(
        coverage_version_id="cv1",
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        plan_version_id="pv1",
        version_number=1,
        status=CoverageVersionStatus.draft,
        items=original_items,
        content_hash=orig_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    coverage_repo.create_plan_with_version(cov_plan, cv)

    new_items = [
        CoverageItem(
            coverage_item_id="ci_new",
            item_key="new_item",
            title="New Item",
            description="Should not be persisted.",
            category=CoverageCategory.background,
            priority=CoveragePriority.required,
            acceptance_criteria=["C_new"],
            display_order=0,
        )
    ]

    with pytest.raises(ValueError, match="COVERAGE_VERSION_CONFLICT"):
        coverage_repo.replace_draft_items(
            coverage_version_id="cv1",
            expected_content_hash="wrong_hash",
            items=new_items,
        )

    current = coverage_repo.get_version("w1", "cv1")
    assert current.content_hash == orig_hash
    assert len(current.items) == 1
    assert current.items[0].coverage_item_id == "ci1"
    assert current.items[0].title == "Background"


# ---------------------------------------------------------------------------
# 4. Plan confirm → Coverage stale cascade
# ---------------------------------------------------------------------------


def test_plan_confirm_cascades_to_coverage_stale(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    pv1 = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv1)

    items = _make_coverage_items()
    items_hash = calculate_coverage_content_hash(items)
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    cv1 = CoveragePlanVersion(
        coverage_version_id="cv1",
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        plan_version_id="pv1",
        version_number=1,
        status=CoverageVersionStatus.confirmed,
        items=items,
        content_hash=items_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    coverage_repo.create_plan_with_version(cov_plan, cv1)

    cv_before = coverage_repo.get_version("w1", "cv1")
    assert cv_before.status == CoverageVersionStatus.confirmed

    new_content = _make_plan_content(title="V2 Plan")
    v2 = plan_repo.create_new_version("rp1", "w1", new_content, "pv1", GenerationMethod.manual)
    plan_repo.confirm_version(v2.plan_version_id)

    cv_after = coverage_repo.get_version("w1", "cv1")
    assert cv_after.status == CoverageVersionStatus.stale, (
        f"Coverage should be stale after confirming a new plan version, got {cv_after.status.value}"
    )

    cov_plan_obj = coverage_repo.get_plan("w1", "cp1")
    assert cov_plan_obj.current_confirmed_version_id is None, (
        "Coverage plan's current_confirmed_version_id should be NULL after stale cascade"
    )


def test_confirm_plan_cascades_draft_coverage_to_stale(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    pv1 = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv1)

    items = _make_coverage_items()
    items_hash = calculate_coverage_content_hash(items)
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    cv1 = CoveragePlanVersion(
        coverage_version_id="cv1",
        coverage_plan_id="cp1",
        workspace_id="w1",
        research_plan_id="rp1",
        plan_version_id="pv1",
        version_number=1,
        status=CoverageVersionStatus.draft,
        items=items,
        content_hash=items_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    coverage_repo.create_plan_with_version(cov_plan, cv1)

    cv_before = coverage_repo.get_version("w1", "cv1")
    assert cv_before.status == CoverageVersionStatus.draft

    new_content = _make_plan_content(title="V2 Plan")
    v2 = plan_repo.create_new_version("rp1", "w1", new_content, "pv1", GenerationMethod.manual)
    plan_repo.confirm_version(v2.plan_version_id)

    cv_after = coverage_repo.get_version("w1", "cv1")
    assert cv_after.status == CoverageVersionStatus.stale, (
        f"Draft coverage should become stale after confirming a new plan version, got {cv_after.status.value}"
    )
