"""Tests for CoveragePlanService application service."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.application.coverage_service import (
    CoveragePlanService,
)
from open_deep_research_app.research_control.domain.canonical import (
    calculate_coverage_content_hash,
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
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


def _make_plan_content(**overrides) -> ResearchPlanContent:
    defaults = {
        "title": "Test Plan",
        "research_question": "What is the impact of X on Y?",
        "objective": "Assess the impact.",
        "key_questions": [
            KeyResearchQuestion(
                key="impact",
                question="What is the impact?",
                priority=CoveragePriority.required,
            ),
            KeyResearchQuestion(
                key="method",
                question="What methods are used?",
                priority=CoveragePriority.high,
            ),
        ],
    }
    defaults.update(overrides)
    return ResearchPlanContent(**defaults)


def _insert_confirmed_plan(plan_repo: ResearchPlanRepository, workspace_id="w1", plan_id="rp1", version_id="pv1") -> ResearchPlanVersion:
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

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
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
        confirmed_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, version)
    return version


def _items_data(*item_keys):
    return [
        {
            "item_key": key,
            "title": f"Title {key}",
            "description": f"Description for {key}",
            "category": "background",
            "priority": "required" if key == "impact" else "high",
            "acceptance_criteria": ["Must cover the topic"],
            "related_key_question_keys": [key],
            "display_order": idx,
        }
        for idx, key in enumerate(item_keys)
    ]


def _items_data_with_deps(deps_by_key: dict):
    items = []
    for idx, (key, deps) in enumerate(deps_by_key.items()):
        items.append({
            "item_key": key,
            "title": f"Title {key}",
            "description": f"Description for {key}",
            "category": "background",
            "priority": "required" if idx == 0 else "high",
            "acceptance_criteria": ["Must cover the topic"],
            "dependencies": deps,
            "related_key_question_keys": ["impact", "method"] if idx == 0 else [key],
            "display_order": idx,
        })
    return items


# ---------------------------------------------------------------------------
# Test 1: Coverage Draft Preview does NOT create database records
# ---------------------------------------------------------------------------


def test_generate_draft_preview_no_db_records(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    mock_items = [
        {"item_key": "impact", "title": "Impact Analysis", "description": "Analyze impact", "category": "background", "priority": "required", "acceptance_criteria": ["Cover"], "related_key_question_keys": ["impact"]},
        {"item_key": "method", "title": "Method Review", "description": "Review methods", "category": "background", "priority": "high", "acceptance_criteria": ["Cover"], "related_key_question_keys": ["method"]},
    ]

    with patch("open_deep_research_app.research_control.application.coverage_service.generate_coverage_draft", return_value=mock_items):
        items_data, gen_info = svc.generate_draft_preview("w1", "pv1", config=None)

    assert len(items_data) == 2
    assert items_data[0]["item_key"] == "impact"
    assert gen_info["method"] == GenerationMethod.llm_draft.value
    assert gen_info["prompt_version"] == "phase4-coverage-v1"

    assert cov_repo.get_plan_by_research_plan("w1", "rp1") is None


def test_generate_draft_preview_rejects_unconfirmed_plan(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title=content.title,
        status=ResearchPlanStatus.active, created_at=_utc_now(), updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, version)

    mock_items = [{"item_key": "k", "title": "T", "description": "D", "acceptance_criteria": ["C"]}]
    with patch("open_deep_research_app.research_control.application.coverage_service.generate_coverage_draft", return_value=mock_items):
        pass

    with pytest.raises(AppError) as exc_info:
        svc.generate_draft_preview("w1", "pv1", config=None)
    assert exc_info.value.code == "PLAN_VERSION_NOT_CONFIRMED"
    assert exc_info.value.status_code == 422


# ---------------------------------------------------------------------------
# Test 2: Create Coverage Plan (from confirmed plan -> success)
# ---------------------------------------------------------------------------


def test_create_coverage_plan_success(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    assert version.status == CoverageVersionStatus.draft
    assert version.version_number == 1
    assert len(version.items) == 2
    assert version.items[0].item_key == "impact"
    assert version.items[1].item_key == "method"

    saved = cov_repo.get_version("w1", version.coverage_version_id)
    assert saved is not None
    assert len(saved.items) == 2


def test_create_coverage_plan_persists_generation_provenance(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    version = svc.create_coverage_plan(
        "w1",
        "rp1",
        "pv1",
        _items_data("impact"),
        generation_method=GenerationMethod.llm_draft,
        generation_metadata={
            "route": "coverage_planner",
            "model": "deepseek:test",
            "llm_called": True,
        },
    )

    assert version.generation_method == GenerationMethod.llm_draft
    assert version.generation_metadata["route"] == "coverage_planner"
    assert version.generation_metadata["model"] == "deepseek:test"
    assert version.generation_metadata["llm_called"] is True

    saved = cov_repo.get_version("w1", version.coverage_version_id)
    assert saved.generation_method == GenerationMethod.llm_draft
    assert saved.generation_metadata["route"] == "coverage_planner"


# ---------------------------------------------------------------------------
# Test 3: Create Coverage Plan from draft plan -> rejected
# ---------------------------------------------------------------------------


def test_create_coverage_plan_draft_plan_rejected(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)
    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title=content.title,
        status=ResearchPlanStatus.active, created_at=_utc_now(), updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, version)

    items_data = _items_data("impact", "method")
    with pytest.raises(AppError) as exc_info:
        svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    assert exc_info.value.code == "PLAN_VERSION_NOT_CONFIRMED"
    assert exc_info.value.status_code == 422


# ---------------------------------------------------------------------------
# Test 4: Replace Draft Items (correct hash -> success, wrong hash -> conflict)
# ---------------------------------------------------------------------------


def test_replace_draft_items_correct_hash_success(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)
    original_hash = version.content_hash

    new_items_data = _items_data("impact", "method", "comparison")
    result = svc.replace_draft_items("w1", version.coverage_version_id, original_hash, new_items_data)

    assert result.coverage_version_id == version.coverage_version_id
    assert len(result.items) == 3
    assert result.items[2].item_key == "comparison"

    saved = cov_repo.get_version("w1", version.coverage_version_id)
    assert len(saved.items) == 3


def test_replace_draft_items_wrong_hash_conflict(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    new_items_data = _items_data("impact")
    with pytest.raises(AppError) as exc_info:
        svc.replace_draft_items("w1", version.coverage_version_id, "wrong_hash_000000000000", new_items_data)

    assert exc_info.value.code == "COVERAGE_VERSION_CONFLICT"
    assert exc_info.value.status_code == 409

    saved = cov_repo.get_version("w1", version.coverage_version_id)
    assert len(saved.items) == 2


def test_replace_draft_items_rejects_confirmed_version(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)
    original_hash = version.content_hash

    svc.confirm_version("w1", version.coverage_version_id, original_hash)

    new_items_data = _items_data("impact")
    with pytest.raises(AppError) as exc_info:
        svc.replace_draft_items("w1", version.coverage_version_id, original_hash, new_items_data)

    assert exc_info.value.code == "COVERAGE_VERSION_NOT_DRAFT"
    assert exc_info.value.status_code == 409


# ---------------------------------------------------------------------------
# Test 5: Confirm Coverage
# ---------------------------------------------------------------------------


def test_confirm_coverage_valid(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    confirmed = svc.confirm_version("w1", version.coverage_version_id, version.content_hash)
    assert confirmed.status == CoverageVersionStatus.confirmed
    assert confirmed.confirmed_at is not None


def test_confirm_coverage_stale_rejected(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE coverage_plan_versions SET status = 'stale' WHERE coverage_version_id = ?",
            (version.coverage_version_id,),
        )
        conn.commit()

    with pytest.raises(AppError) as exc_info:
        svc.confirm_version("w1", version.coverage_version_id, version.content_hash)

    assert exc_info.value.code == "COVERAGE_VERSION_CONFLICT"
    assert "Stale coverage cannot be confirmed" in exc_info.value.message
    assert exc_info.value.status_code == 409


def test_confirm_coverage_idempotent(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    first = svc.confirm_version("w1", version.coverage_version_id, version.content_hash)
    assert first.status == CoverageVersionStatus.confirmed

    second = svc.confirm_version("w1", version.coverage_version_id, first.content_hash)
    assert second.status == CoverageVersionStatus.confirmed
    assert second.coverage_version_id == first.coverage_version_id


def test_confirm_coverage_wrong_hash_on_confirmed(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data("impact", "method")
    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    svc.confirm_version("w1", version.coverage_version_id, version.content_hash)

    with pytest.raises(AppError) as exc_info:
        svc.confirm_version("w1", version.coverage_version_id, "different_hash_00000000")

    assert exc_info.value.code == "COVERAGE_VERSION_CONFLICT"
    assert exc_info.value.status_code == 409


def test_confirm_coverage_rejects_empty_items(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    empty_items: list[CoverageItem] = []
    content_hash = calculate_coverage_content_hash(empty_items)

    now = _utc_now()
    cov_plan = CoveragePlan(
        coverage_plan_id="cp1", workspace_id="w1", research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=now, updated_at=now,
    )
    cov_version = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.draft,
        items=empty_items, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=now, updated_at=now,
    )
    cov_repo.create_plan_with_version(cov_plan, cov_version)

    with pytest.raises(AppError) as exc_info:
        svc.confirm_version("w1", "cv1", content_hash)

    assert exc_info.value.code == "COVERAGE_VALIDATION_FAILED"
    assert exc_info.value.status_code == 422


# ---------------------------------------------------------------------------
# Test 6: Dependency cycle rejection on confirm
# ---------------------------------------------------------------------------


def test_confirm_coverage_dependency_cycle_rejected(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data_with_deps({
        "A": ["B"],
        "B": ["A"],
    })

    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    with pytest.raises(AppError) as exc_info:
        svc.confirm_version("w1", version.coverage_version_id, version.content_hash)

    assert exc_info.value.code == "COVERAGE_VALIDATION_FAILED"
    assert exc_info.value.status_code == 422
    diagnostics = exc_info.value.details.get("diagnostics", [])
    cycle_errors = [d for d in diagnostics if "CYCLE" in d.get("code", "")]
    assert len(cycle_errors) > 0


def test_confirm_coverage_self_dependency_rejected(tmp_path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    cov_repo = CoveragePlanRepository(db_path)
    svc = CoveragePlanService(cov_repo, plan_repo)

    _insert_confirmed_plan(plan_repo)

    items_data = _items_data_with_deps({
        "A": ["A"],
        "B": [],
    })

    version = svc.create_coverage_plan("w1", "rp1", "pv1", items_data)

    with pytest.raises(AppError) as exc_info:
        svc.confirm_version("w1", version.coverage_version_id, version.content_hash)

    assert exc_info.value.code == "COVERAGE_VALIDATION_FAILED"
    diagnostics = exc_info.value.details.get("diagnostics", [])
    self_errors = [d for d in diagnostics if "SELF" in d.get("code", "")]
    assert len(self_errors) > 0
