"""Tests for ResearchPlanService."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.application.plan_service import (
    ResearchPlanService,
)
from open_deep_research_app.research_control.domain.canonical import (
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.enums import (
    CoveragePriority,
    GenerationMethod,
    PlanVersionStatus,
    ResearchPlanStatus,
)
from open_deep_research_app.research_control.domain.errors import (
    PLAN_VALIDATION_FAILED,
    PLAN_VERSION_CONFLICT,
    PLAN_VERSION_NOT_DRAFT,
    RESEARCH_PLAN_ARCHIVED,
    RESEARCH_PLAN_NOT_FOUND,
)
from open_deep_research_app.research_control.domain.models import (
    KeyResearchQuestion,
    PlanClarification,
    ResearchConstraints,
    ResearchPlanContent,
    ResearchScope,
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


def _setup_db(tmp_path) -> Path:
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


# --------------------------------------------------------------------------- 
# 1. Plan Draft Preview (LLM mocked)
# --------------------------------------------------------------------------- 

def test_generate_draft_preview_success(tmp_path):
    """Mocked LLM returns ResearchPlanContent + generation metadata."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    mock_content = _make_plan_content(title="Generated Draft")

    with patch(
        "open_deep_research_app.research_control.application.plan_service.generate_plan_draft",
        return_value=mock_content,
    ) as mock_fn:
        content, gen_info = service.generate_draft_preview(
            workspace_id="w1",
            research_question="What is X?",
            config={},
        )

    assert content.title == "Generated Draft"
    assert gen_info["method"] == GenerationMethod.llm_draft.value
    assert gen_info["prompt_version"] == "phase4-plan-v1"
    mock_fn.assert_called_once_with(
        research_question="What is X?",
        config={},
        source_catalog="",
        conversation_context="",
        user_constraints="",
    )


def test_generate_draft_preview_llm_failure(tmp_path):
    """LLM runtime error raises AppError with 502."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)

    with patch(
        "open_deep_research_app.research_control.application.plan_service.generate_plan_draft",
        side_effect=RuntimeError("LLM error"),
    ):
        with pytest.raises(AppError) as exc_info:
            service.generate_draft_preview(
                workspace_id="w1",
                research_question="What is X?",
                config={},
            )
        assert exc_info.value.code == "PLAN_DRAFT_GENERATION_FAILED"
        assert exc_info.value.status_code == 502


# --------------------------------------------------------------------------- 
# 2. Create Plan
# --------------------------------------------------------------------------- 

def test_create_plan_active_workspace_success(tmp_path):
    """Active workspace: plan and draft version created."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content(title="My Plan")

    version = service.create_plan("w1", content)

    assert version.version_number == 1
    assert version.status == PlanVersionStatus.draft
    assert version.content.title == "My Plan"
    assert version.content_hash == calculate_plan_content_hash(content)

    plan = repo.get_plan("w1", version.research_plan_id)
    assert plan is not None
    assert plan.status == ResearchPlanStatus.active
    assert plan.latest_version_id == version.plan_version_id
    assert plan.latest_version_number == 1

    stored_version = repo.get_version("w1", version.plan_version_id)
    assert stored_version is not None
    assert stored_version.content.title == "My Plan"


# --------------------------------------------------------------------------- 
# 3. Replace Plan Draft
# --------------------------------------------------------------------------- 

def test_replace_draft_correct_hash_success(tmp_path):
    """Matching expected_content_hash replaces content."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content(title="Original")
    v = service.create_plan("w1", content)
    original_hash = v.content_hash

    new_content = _make_plan_content(title="Updated")
    result = service.replace_draft("w1", v.plan_version_id, original_hash, new_content)

    assert result.content.title == "Updated"
    assert result.content_hash != original_hash
    assert result.plan_version_id == v.plan_version_id


def test_replace_draft_wrong_hash_conflict(tmp_path):
    """Wrong expected_content_hash raises CONFLICT 409."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)

    new_content = _make_plan_content(title="Updated")
    with pytest.raises(AppError) as exc_info:
        service.replace_draft("w1", v.plan_version_id, "wrong_hash", new_content)
    assert exc_info.value.code == PLAN_VERSION_CONFLICT
    assert exc_info.value.status_code == 409


def test_replace_draft_confirmed_rejected(tmp_path):
    """Confirmed version cannot be replaced."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)
    service.confirm_version("w1", v.plan_version_id, v.content_hash)

    new_content = _make_plan_content(title="Updated")
    with pytest.raises(AppError) as exc_info:
        service.replace_draft("w1", v.plan_version_id, v.content_hash, new_content)
    assert exc_info.value.code == PLAN_VERSION_NOT_DRAFT
    assert exc_info.value.status_code == 409


def test_replace_draft_superseded_rejected(tmp_path):
    """Superseded version cannot be replaced."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v1 = service.create_plan("w1", content)
    service.confirm_version("w1", v1.plan_version_id, v1.content_hash)

    v2 = service.create_new_version("w1", v1.research_plan_id, v1.plan_version_id)
    service.confirm_version("w1", v2.plan_version_id, v2.content_hash)

    new_content = _make_plan_content(title="Updated")
    with pytest.raises(AppError) as exc_info:
        service.replace_draft("w1", v1.plan_version_id, v1.content_hash, new_content)
    assert exc_info.value.code == PLAN_VERSION_NOT_DRAFT
    assert exc_info.value.status_code == 409


# --------------------------------------------------------------------------- 
# 4. Confirm Plan
# --------------------------------------------------------------------------- 

def test_confirm_valid_draft_success(tmp_path):
    """Valid draft transitions to confirmed."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)

    confirmed = service.confirm_version("w1", v.plan_version_id, v.content_hash)

    assert confirmed.status == PlanVersionStatus.confirmed
    plan = repo.get_plan("w1", v.research_plan_id)
    assert plan.current_confirmed_version_id == v.plan_version_id


def test_confirm_open_clarification_422(tmp_path):
    """Open clarification triggers validation error → 422."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content(clarifications=[
        PlanClarification(key="c1", question="Q?", field_path="scope", status="open"),
    ])
    v = service.create_plan("w1", content)

    with pytest.raises(AppError) as exc_info:
        service.confirm_version("w1", v.plan_version_id, v.content_hash)
    assert exc_info.value.code == PLAN_VALIDATION_FAILED
    assert exc_info.value.status_code == 422
    assert any(
        "OPEN" in d["code"]
        for d in exc_info.value.details.get("diagnostics", [])
    )


def test_confirm_hash_mismatch_when_already_confirmed_409(tmp_path):
    """Reconfirm with wrong expected_content_hash → 409."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)
    service.confirm_version("w1", v.plan_version_id, v.content_hash)

    with pytest.raises(AppError) as exc_info:
        service.confirm_version("w1", v.plan_version_id, "wrong_hash")
    assert exc_info.value.code == PLAN_VERSION_CONFLICT
    assert exc_info.value.status_code == 409


def test_confirm_idempotent_reconfirm_200(tmp_path):
    """Reconfirm with matching hash returns existing confirmed version."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)
    confirmed = service.confirm_version("w1", v.plan_version_id, v.content_hash)

    reconfirmed = service.confirm_version("w1", v.plan_version_id, v.content_hash)

    assert reconfirmed.status == PlanVersionStatus.confirmed
    assert reconfirmed.plan_version_id == confirmed.plan_version_id


# --------------------------------------------------------------------------- 
# 5. Create New Version
# --------------------------------------------------------------------------- 

def test_create_new_version_from_confirmed_success(tmp_path):
    """Confirmed plan → create new draft version."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v1 = service.create_plan("w1", content)
    service.confirm_version("w1", v1.plan_version_id, v1.content_hash)

    v2 = service.create_new_version("w1", v1.research_plan_id, v1.plan_version_id)

    assert v2.version_number == 2
    assert v2.status == PlanVersionStatus.draft
    assert v2.based_on_version_id == v1.plan_version_id
    assert v2.research_plan_id == v1.research_plan_id

    plan = repo.get_plan("w1", v1.research_plan_id)
    assert plan.latest_version_id == v2.plan_version_id
    assert plan.latest_version_number == 2


def test_create_new_version_archived_plan_rejected(tmp_path):
    """Archived plan cannot have new versions."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)
    service.archive_plan("w1", v.research_plan_id)

    with pytest.raises(AppError) as exc_info:
        service.create_new_version("w1", v.research_plan_id, v.plan_version_id)
    assert exc_info.value.code == RESEARCH_PLAN_ARCHIVED
    assert exc_info.value.status_code == 409


# --------------------------------------------------------------------------- 
# 6. Archive Plan
# --------------------------------------------------------------------------- 

def test_archive_plan_success(tmp_path):
    """Active plan transitions to archived."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)
    content = _make_plan_content()
    v = service.create_plan("w1", content)

    service.archive_plan("w1", v.research_plan_id)

    plan = repo.get_plan("w1", v.research_plan_id)
    assert plan.status == ResearchPlanStatus.archived


def test_archive_nonexistent_plan(tmp_path):
    """Archiving a nonexistent plan → 404."""
    db_path = _setup_db(tmp_path)
    repo = ResearchPlanRepository(db_path)
    service = ResearchPlanService(plan_repo=repo)

    with pytest.raises(AppError) as exc_info:
        service.archive_plan("w1", "nonexistent")
    assert exc_info.value.code == RESEARCH_PLAN_NOT_FOUND
    assert exc_info.value.status_code == 404
