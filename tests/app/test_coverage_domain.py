"""Tests for coverage domain models, validators, repositories, and service."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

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
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
)
from open_deep_research_app.research_control.domain.validators import (
    MINIMUM_COVERAGE_VALIDATOR,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db(tmp_path) -> Path:
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


def _make_confirmed_plan(plan_id="rp1", version_id="pv1", workspace_id="w1"):
    content = ResearchPlanContent(
        title="Test",
        research_question="What is X?",
        objective="Assess X.",
        key_questions=[
            KeyResearchQuestion(key="impact", question="Q?", priority=CoveragePriority.required),
            KeyResearchQuestion(key="method", question="Q2?", priority=CoveragePriority.high),
        ],
    )
    return ResearchPlanVersion(
        plan_version_id=version_id,
        research_plan_id=plan_id,
        workspace_id=workspace_id,
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
        confirmed_at=_utc_now(),
    )


def _make_items(*item_keys) -> list[CoverageItem]:
    items = []
    for idx, key in enumerate(item_keys):
        items.append(CoverageItem(
            coverage_item_id=f"ci{idx}",
            item_key=key,
            title=f"Item {key}",
            description=f"Description {key}",
            category=CoverageCategory.background,
            priority=CoveragePriority.required if idx == 0 else CoveragePriority.high,
            acceptance_criteria=["Must cover topic"],
            related_key_question_keys=["impact", "method"] if idx == 0 else [key],
            display_order=idx,
        ))
    return items


def _make_full_items(*item_keys) -> list[CoverageItem]:
    items = []
    for idx, key in enumerate(item_keys):
        items.append(CoverageItem(
            coverage_item_id=f"ci{idx}",
            item_key=key,
            title=f"Item {key}",
            description=f"Description {key}",
            category=CoverageCategory.background,
            priority=CoveragePriority.required if idx == 0 else CoveragePriority.high,
            acceptance_criteria=["Must cover topic"],
            related_key_question_keys=[key],
            display_order=idx,
        ))
    return items


# --- Validator Tests ---


def test_coverage_validator_accepts_valid_coverage():
    plan = _make_confirmed_plan()
    items = _make_full_items("impact", "method")
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    assert len([d for d in result.diagnostics if d.severity == "error"]) == 0


def test_coverage_validator_rejects_empty_items():
    plan = _make_confirmed_plan()
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=[], content_hash=calculate_coverage_content_hash([]),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    assert len([d for d in result.diagnostics if d.severity == "error"]) > 0


def test_coverage_validator_rejects_duplicate_item_keys():
    plan = _make_confirmed_plan()
    items = [
        CoverageItem(
            coverage_item_id="ci1", item_key="k", title="A", description="A",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C"], display_order=0,
        ),
        CoverageItem(
            coverage_item_id="ci2", item_key="k", title="B", description="B",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C"], display_order=1,
        ),
    ]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "DUPLICATE" in d.code]
    assert len(errors) > 0


def test_coverage_validator_rejects_missing_acceptance_criteria():
    plan = _make_confirmed_plan()
    items = [
        CoverageItem(
            coverage_item_id="ci1", item_key="k", title="A", description="A",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=[], display_order=0,
        ),
    ]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "ACCEPTANCE" in d.code]
    assert len(errors) > 0


def test_coverage_validator_rejects_self_dependency():
    plan = _make_confirmed_plan()
    items = [
        CoverageItem(
            coverage_item_id="ci1", item_key="k1", title="A", description="A",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C"], dependencies=["k1"],
            related_key_question_keys=["impact"], display_order=0,
        ),
    ]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "SELF" in d.code]
    assert len(errors) > 0


def test_coverage_validator_detects_dependency_cycle():
    plan = _make_confirmed_plan()
    items = [
        CoverageItem(
            coverage_item_id="ci1", item_key="A", title="A", description="A",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C"], dependencies=["B"],
            related_key_question_keys=["impact"], display_order=0,
        ),
        CoverageItem(
            coverage_item_id="ci2", item_key="B", title="B", description="B",
            category=CoverageCategory.background, priority=CoveragePriority.high,
            acceptance_criteria=["C"], dependencies=["A"],
            related_key_question_keys=["method"], display_order=1,
        ),
    ]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "CYCLE" in d.code]
    assert len(errors) > 0


def test_coverage_validator_flags_unmapped_key_question():
    plan = _make_confirmed_plan()
    items = _make_full_items("impact")
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "UNMAPPED" in d.code]
    assert len(errors) > 0


def test_coverage_validator_plan_must_be_confirmed():
    plan = _make_confirmed_plan()
    plan = ResearchPlanVersion(
        plan_version_id=plan.plan_version_id, research_plan_id=plan.research_plan_id,
        workspace_id=plan.workspace_id, version_number=plan.version_number,
        status=PlanVersionStatus.draft,
        content=plan.content, content_hash=plan.content_hash,
        generation_method=plan.generation_method,
        created_at=plan.created_at, updated_at=plan.updated_at,
    )
    items = _make_full_items("impact", "method")
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    result = MINIMUM_COVERAGE_VALIDATOR.validate_for_confirmation(coverage, plan)
    errors = [d for d in result.diagnostics if d.severity == "error" and "NOT_CONFIRMED" in d.code]
    assert len(errors) > 0


# --- Repository Tests ---


def test_create_coverage_plan_and_version(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)

    pc = ResearchPlanContent(
        title="T", research_question="Q", objective="O",
        key_questions=[KeyResearchQuestion(key="k", question="Q?", priority=CoveragePriority.required)],
    )
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=pc, content_hash=calculate_plan_content_hash(pc),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    items = _make_full_items("k")
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1", workspace_id="w1", research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cov_version = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )

    cov_repo.create_plan_with_version(cov_plan, cov_version)
    assert cov_repo.get_plan("w1", "cp1") is not None
    loaded = cov_repo.get_version("w1", "cv1")
    assert loaded is not None
    assert len(loaded.items) == 1
    assert loaded.items[0].item_key == "k"


def test_confirm_coverage_version(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)

    pc = ResearchPlanContent(
        title="T", research_question="Q", objective="O",
        key_questions=[KeyResearchQuestion(key="k", question="Q?", priority=CoveragePriority.required)],
    )
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=pc, content_hash=calculate_plan_content_hash(pc),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    items = _make_full_items("k")
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1", workspace_id="w1", research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cv = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cov_repo.create_plan_with_version(cov_plan, cv)
    confirmed = cov_repo.confirm_version("cv1")
    assert confirmed.status == CoverageVersionStatus.confirmed


def test_replace_coverage_draft_items(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)

    pc = ResearchPlanContent(
        title="T", research_question="Q", objective="O",
        key_questions=[KeyResearchQuestion(key="k", question="Q?", priority=CoveragePriority.required)],
    )
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=pc, content_hash=calculate_plan_content_hash(pc),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    items = _make_full_items("k")
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1", workspace_id="w1", research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cv = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cov_repo.create_plan_with_version(cov_plan, cv)

    new_items = _make_full_items("k2")
    result = cov_repo.replace_draft_items("cv1", calculate_coverage_content_hash(items), new_items)
    assert len(result.items) == 1
    assert result.items[0].item_key == "k2"


def test_stale_coverage_cannot_confirm_via_repo(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)

    pc = ResearchPlanContent(
        title="T", research_question="Q", objective="O",
        key_questions=[KeyResearchQuestion(key="k", question="Q?", priority=CoveragePriority.required)],
    )
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    pv = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=pc, content_hash=calculate_plan_content_hash(pc),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, pv)

    items = _make_full_items("k")
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1", workspace_id="w1", research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cv = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=items, content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    cov_repo.create_plan_with_version(cov_plan, cv)

    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE coverage_plan_versions SET status = 'stale' WHERE coverage_version_id = 'cv1'"
        )
        conn.commit()

    with pytest.raises(ValueError, match="NOT_DRAFT"):
        cov_repo.confirm_version("cv1")
