"""Tests for research plan domain models, canonicalization, validators, and service."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.canonical import (
    calculate_coverage_content_hash,
    calculate_plan_content_hash,
    canonical_json,
)
from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory,
    CoveragePriority,
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageItem,
    KeyResearchQuestion,
    PlanClarification,
    ResearchConstraints,
    ResearchPlan,
    ResearchPlanContent,
    ResearchPlanVersion,
    ResearchScope,
    SourcePolicy,
)
from open_deep_research_app.research_control.domain.validators import (
    PLAN_VALIDATOR,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    ResearchPlanRepository,
)


def _utc_now():
    return datetime.now(UTC)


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
            )
        ],
        "constraints": ResearchConstraints(),
        "scope": ResearchScope(),
    }
    defaults.update(overrides)
    return ResearchPlanContent(**defaults)


# --- Canonicalization Tests ---


def test_canonical_json_stable():
    a = {"b": 2, "a": 1}
    b = {"a": 1, "b": 2}
    assert canonical_json(a) == canonical_json(b)


def test_canonical_json_list_order_matters():
    a = {"items": [1, 2, 3]}
    b = {"items": [3, 2, 1]}
    assert canonical_json(a) != canonical_json(b)


def test_plan_content_hash_stable():
    content = _make_plan_content()
    h1 = calculate_plan_content_hash(content)
    h2 = calculate_plan_content_hash(content)
    assert h1 == h2


def test_plan_content_hash_changes_with_content():
    h1 = calculate_plan_content_hash(_make_plan_content(title="A"))
    h2 = calculate_plan_content_hash(_make_plan_content(title="B"))
    assert h1 != h2


def test_coverage_hash_stable():
    items = [
        CoverageItem(
            coverage_item_id="ci1", item_key="k1", title="T1", description="D1",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C1"], display_order=0,
        )
    ]
    h1 = calculate_coverage_content_hash(items)
    h2 = calculate_coverage_content_hash(items)
    assert h1 == h2


def test_coverage_hash_excludes_coverage_item_id():
    items1 = [
        CoverageItem(
            coverage_item_id="ci_a", item_key="k1", title="T1", description="D1",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C1"], display_order=0,
        )
    ]
    items2 = [
        CoverageItem(
            coverage_item_id="ci_b", item_key="k1", title="T1", description="D1",
            category=CoverageCategory.background, priority=CoveragePriority.required,
            acceptance_criteria=["C1"], display_order=0,
        )
    ]
    assert calculate_coverage_content_hash(items1) == calculate_coverage_content_hash(items2)


# --- Validator Tests ---


def test_plan_validator_accepts_valid_plan():
    content = _make_plan_content()
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error"]
    assert len(errors) == 0


def test_plan_validator_rejects_missing_question():
    content = _make_plan_content()
    content.research_question = ""
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error"]
    assert len(errors) > 0


def test_plan_validator_rejects_no_key_questions():
    content = _make_plan_content(key_questions=[])
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error"]
    assert len(errors) > 0


def test_plan_validator_rejects_duplicate_kq_keys():
    content = _make_plan_content(key_questions=[
        KeyResearchQuestion(key="dup", question="Q1", priority=CoveragePriority.required),
        KeyResearchQuestion(key="dup", question="Q2", priority=CoveragePriority.high),
    ])
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error" and "DUPLICATE" in d.code]
    assert len(errors) > 0


def test_plan_validator_rejects_open_clarification():
    content = _make_plan_content(clarifications=[
        PlanClarification(key="c1", question="Q?", field_path="scope", status="open"),
    ])
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error" and "OPEN" in d.code]
    assert len(errors) > 0


def test_plan_validator_rejects_date_inverted():
    content = _make_plan_content(constraints=ResearchConstraints(
        publication_date_from="2024-05-01",
        publication_date_to="2020-01-01",
    ))
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error" and "DATE_RANGE" in d.code]
    assert len(errors) > 0


def test_plan_validator_rejects_source_family_conflict():
    content = _make_plan_content(source_policy=SourcePolicy(
        required_source_families=["web"],
        excluded_source_families=["web"],
    ))
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error" and "CONFLICT" in d.code]
    assert len(errors) > 0


def test_plan_validator_rejects_hash_mismatch():
    content = _make_plan_content()
    wrong_hash = "0000" + calculate_plan_content_hash(content)[4:]
    version = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=wrong_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    diags = PLAN_VALIDATOR.validate_for_confirmation(version)
    errors = [d for d in diags if d.severity == "error" and "HASH" in d.code]
    assert len(errors) > 0


# --- Repository Tests --- (need workspaces setup)


def _setup_db(tmp_path) -> Path:
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    from open_deep_research_app.db.app_db import get_connection
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


def test_create_plan_and_version(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active, latest_version_id="v1",
        latest_version_number=1,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )

    repo.create_plan_with_version(plan, version)
    assert repo.get_plan("w1", "rp1") is not None
    assert repo.get_version("w1", "v1") is not None


def test_confirm_plan_version(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )

    repo.create_plan_with_version(plan, version)
    confirmed = repo.confirm_version("v1")
    assert confirmed.status == PlanVersionStatus.confirmed

    updated_plan = repo.get_plan("w1", "rp1")
    assert updated_plan.current_confirmed_version_id == "v1"


def test_create_v2_and_confirm_supersedes_v1(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    v1 = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, v1)
    repo.confirm_version("v1")

    new_content = _make_plan_content(title="V2 Plan")
    v2 = repo.create_new_version("rp1", "w1", new_content, "v1", GenerationMethod.manual)
    assert v2.version_number == 2
    assert v2.status == PlanVersionStatus.draft

    repo.confirm_version(v2.plan_version_id)
    old = repo.get_version("w1", "v1")
    assert old.status == PlanVersionStatus.superseded


def test_replace_draft_with_hash_check(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    v1 = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, v1)

    new_content = _make_plan_content(title="Updated")
    new_hash = calculate_plan_content_hash(new_content)
    repo.replace_draft_content("v1", content_hash, new_content, new_hash, _utc_now())

    updated = repo.get_version("w1", "v1")
    assert updated.content.title == "Updated"


def test_replace_draft_wrong_hash_rejects(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    v1 = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, v1)

    new_content = _make_plan_content(title="Updated")
    with pytest.raises(ValueError, match="CONFLICT"):
        repo.replace_draft_content("v1", "wrong_hash", new_content, "abc", _utc_now())


def test_single_draft_constraint(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    v1 = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, v1)

    with pytest.raises(ValueError, match="DRAFT_ALREADY_EXISTS"):
        repo.create_new_version("rp1", "w1", _make_plan_content(title="V2"), "v1", GenerationMethod.manual)


def test_archive_plan(tmp_path):
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()

    plan = ResearchPlan(
        research_plan_id="rp1", workspace_id="w1", title="T",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    v1 = ResearchPlanVersion(
        plan_version_id="v1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.draft,
        content=content, content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, v1)
    repo.archive_plan("rp1")
    p = repo.get_plan("w1", "rp1")
    assert p.status == ResearchPlanStatus.archived
