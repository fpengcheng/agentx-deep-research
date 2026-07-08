"""Tests for ResearchInputCompiler and render_research_brief."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.application.research_input_compiler import (
    ResearchInputCompiler,
    render_research_brief,
)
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
    SnapshotRepository,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSettingsVersionRepository,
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
        "objective": "Assess the impact of X on Y comprehensively.",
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


def _create_plan_and_confirm(db_path: Path, workspace_id: str = "w1") -> tuple[ResearchPlan, ResearchPlanVersion]:
    repo = ResearchPlanRepository(db_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id=workspace_id,
        title="Test Plan",
        status=ResearchPlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    version = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id=workspace_id,
        version_number=1,
        status=PlanVersionStatus.draft,
        content=content,
        content_hash=content_hash,
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, version)
    confirmed_version = repo.confirm_version("pv1")
    return repo.get_plan(workspace_id, "rp1"), confirmed_version


def _create_coverage(
    db_path: Path,
    workspace_id: str = "w1",
    plan_version_id: str = "pv1",
    status: CoverageVersionStatus = CoverageVersionStatus.draft,
) -> CoveragePlanVersion:
    repo = CoveragePlanRepository(db_path)
    items = [
        CoverageItem(
            coverage_item_id="ci1",
            item_key="bg1",
            title="Background Overview",
            description="Provide background on X and Y.",
            category=CoverageCategory.background,
            priority=CoveragePriority.required,
            acceptance_criteria=["Covers key background facts"],
            related_key_question_keys=["impact"],
            display_order=0,
        )
    ]

    plan = CoveragePlan(
        coverage_plan_id="cp1",
        workspace_id=workspace_id,
        research_plan_id="rp1",
        status=CoveragePlanStatus.active,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    version = CoveragePlanVersion(
        coverage_version_id="cv1",
        coverage_plan_id="cp1",
        workspace_id=workspace_id,
        research_plan_id="rp1",
        plan_version_id=plan_version_id,
        version_number=1,
        status=status,
        items=items,
        content_hash=calculate_coverage_content_hash(items),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    repo.create_plan_with_version(plan, version)
    return repo.get_version(workspace_id, "cv1")


# ---------------------------------------------------------------------------
# render_research_brief golden test
# ---------------------------------------------------------------------------


def test_render_research_brief_golden():
    content = ResearchPlanContent(
        title="Test Plan",
        research_question="What is the impact of X on Y?",
        objective="Assess the impact of X on Y comprehensively.",
        background="X is a technology that affects Y.",
        scope=ResearchScope(
            time_range="2020-2024",
            geographic_scope=["Global"],
            target_entities=["Companies", "Governments"],
            included_topics=["AI", "Regulation"],
            depth="deep",
        ),
        exclusions=["Z technology"],
        key_questions=[
            KeyResearchQuestion(
                key="impact",
                question="What is the impact?",
                priority=CoveragePriority.required,
                rationale="Core question.",
            ),
            KeyResearchQuestion(
                key="mitigation",
                question="How can impacts be mitigated?",
                priority=CoveragePriority.high,
                rationale="Secondary question.",
            ),
        ],
        constraints=ResearchConstraints(
            languages=["en", "zh"],
            publication_date_from="2020-01-01",
            publication_date_to="2024-12-31",
            excluded_domains=["example.com"],
            methodological_constraints=["Peer-reviewed only"],
        ),
        source_policy=SourcePolicy(
            preferred_source_families=["web", "academic"],
            required_source_families=["academic"],
            allowed_source_families=["web", "news"],
            excluded_source_families=["social_media"],
        ),
    )

    version = ResearchPlanVersion(
        plan_version_id="pv1",
        research_plan_id="rp1",
        workspace_id="w1",
        version_number=1,
        status=PlanVersionStatus.confirmed,
        content=content,
        content_hash="abc123",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )

    brief = render_research_brief(version)

    assert "# Research Question" in brief
    assert "What is the impact of X on Y?" in brief
    assert "# Objective" in brief
    assert "Assess the impact of X on Y comprehensively." in brief
    assert "# Background" in brief
    assert "X is a technology that affects Y." in brief
    assert "# Scope" in brief
    assert "## Time Range" in brief
    assert "2020-2024" in brief
    assert "## Geographic Scope" in brief
    assert "Global" in brief
    assert "## Target Entities" in brief
    assert "Companies, Governments" in brief
    assert "## Included Topics" in brief
    assert "AI, Regulation" in brief
    assert "## Depth" in brief
    assert "deep" in brief
    assert "# Exclusions" in brief
    assert "- Z technology" in brief
    assert "# Key Research Questions" in brief
    assert "## impact [REQUIRED]" in brief
    assert "What is the impact?" in brief
    assert "*Rationale: Core question.*" in brief
    assert "## mitigation [HIGH]" in brief
    assert "How can impacts be mitigated?" in brief
    assert "*Rationale: Secondary question.*" in brief
    assert "# Research Constraints" in brief
    assert "Languages: en, zh" in brief
    assert "Publication date from: 2020-01-01" in brief
    assert "Publication date to: 2024-12-31" in brief
    assert "Excluded domains: example.com" in brief
    assert "- Peer-reviewed only" in brief
    assert "# Source Policy" in brief
    assert "Preferred source families: web, academic" in brief
    assert "Required source families: academic" in brief
    assert "Allowed source families: web, news" in brief
    assert "Excluded source families: social_media" in brief
    assert "# Output Requirements" in brief
    assert "Language: zh-CN" in brief
    assert "Format: markdown" in brief


# ---------------------------------------------------------------------------
# Compiler tests
# ---------------------------------------------------------------------------


def test_compiler_succeeds_with_confirmed_plan_and_draft_coverage(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.draft)

    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    snapshot = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="s1",
    )

    assert snapshot.snapshot_id is not None
    assert snapshot.checksum is not None
    assert len(snapshot.checksum) == 64
    assert snapshot.schema_version == "1.0"
    assert snapshot.research_brief_override is not None
    assert "# Research Question" in snapshot.research_brief_override
    assert snapshot.coverage_plan_override is not None


def test_compiler_preserves_plan_source_policy_in_snapshot(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)
    content = _make_plan_content(
        source_policy=SourcePolicy(
            preferred_source_families=["official_doc", "academic"],
            required_source_families=["official_doc"],
            allowed_source_families=["official_doc", "company_doc"],
            excluded_source_families=["content_farm"],
            preferred_languages=["en"],
            recency_requirement="latest_available",
            allow_external_search=True,
            allow_workspace_sources=True,
        )
    )
    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test Plan",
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
        content_hash=calculate_plan_content_hash(content),
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    plan_repo.create_plan_with_version(plan, version)
    plan_repo.confirm_version("pv1")
    _create_coverage(db_path, status=CoverageVersionStatus.draft)

    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=CoveragePlanRepository(db_path),
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    snapshot = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="s1",
    )

    assert snapshot.source_policy.preferred_source_families == [
        "official_doc",
        "academic",
    ]
    assert snapshot.source_policy.required_source_families == ["official_doc"]
    assert snapshot.source_policy.allowed_source_families == [
        "official_doc",
        "company_doc",
    ]
    assert snapshot.source_policy.excluded_source_families == ["content_farm"]
    assert snapshot.source_policy.preferred_languages == ["en"]
    assert snapshot.source_policy.recency_requirement == "latest_available"


def test_compiler_expands_named_source_policy_from_workspace_settings(
    tmp_path: Path,
):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.draft)

    settings_repo = WorkspaceSettingsVersionRepository(db_path)
    payload = WorkspaceSettingsPayload()
    payload.research_defaults.source_scope = "workspace_web"
    payload.research_defaults.source_policy_name = "official"
    settings_repo.create(
        settings_version_id="sv-official",
        workspace_id="w1",
        version=1,
        settings=payload,
        created_at=_utc_now().isoformat(),
        activated_at=_utc_now().isoformat(),
    )

    compiler = ResearchInputCompiler(
        plan_repo=ResearchPlanRepository(db_path),
        coverage_repo=CoveragePlanRepository(db_path),
        snapshot_repo=SnapshotRepository(db_path),
        settings_repo=settings_repo,
        source_repo=None,
    )

    snapshot = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="sv-official",
    )

    assert snapshot.source_policy.retrieval_mode == "external_allowed"
    assert snapshot.source_policy.policy_name == "official"
    assert snapshot.source_policy.allowed_source_families == [
        "official_doc",
        "company_doc",
        "code",
    ]
    assert snapshot.source_policy.excluded_source_families == [
        "low_quality_web",
        "content_farm",
        "unaffiliated_blog",
    ]
    assert snapshot.source_policy.min_source_constraint_score == 0.7
    assert snapshot.source_policy.fallback_policy == {
        "allow_company_doc_if_formal_standard_missing": True,
        "record_fallback_reason": True,
    }


def test_compiler_auto_source_policy_uses_web_research_for_external_modes(
    tmp_path: Path,
):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.draft)

    settings_repo = WorkspaceSettingsVersionRepository(db_path)
    payload = WorkspaceSettingsPayload()
    payload.research_defaults.source_scope = "web_for_gaps"
    payload.research_defaults.source_policy_name = "auto"
    settings_repo.create(
        settings_version_id="sv-auto",
        workspace_id="w1",
        version=1,
        settings=payload,
        created_at=_utc_now().isoformat(),
        activated_at=_utc_now().isoformat(),
    )

    compiler = ResearchInputCompiler(
        plan_repo=ResearchPlanRepository(db_path),
        coverage_repo=CoveragePlanRepository(db_path),
        snapshot_repo=SnapshotRepository(db_path),
        settings_repo=settings_repo,
        source_repo=None,
    )

    snapshot = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="sv-auto",
    )

    assert snapshot.source_policy.retrieval_mode == "web_for_gaps"
    assert snapshot.source_policy.policy_name == "web_research"
    assert snapshot.source_policy.allowed_source_families == [
        "web",
        "official_doc",
        "company_doc",
        "peer_reviewed_journal",
        "academic_preprint",
    ]
    assert snapshot.source_policy.excluded_source_families == [
        "low_quality_web",
        "content_farm",
    ]
    assert snapshot.source_policy.min_source_constraint_score == 0.45


def test_compiler_succeeds_with_confirmed_plan_and_confirmed_coverage(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.draft)
    coverage_repo = CoveragePlanRepository(db_path)
    coverage_repo.confirm_version("cv1")

    plan_repo = ResearchPlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    snapshot = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="s1",
    )

    assert snapshot.snapshot_id is not None
    assert snapshot.checksum is not None


def test_compiler_rejects_unconfirmed_plan(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    content = _make_plan_content()
    content_hash = calculate_plan_content_hash(content)

    plan_repo = ResearchPlanRepository(db_path)
    plan = ResearchPlan(
        research_plan_id="rp1",
        workspace_id="w1",
        title="Test Plan",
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
    plan_repo.create_plan_with_version(plan, version)

    _create_coverage(db_path)

    coverage_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    with pytest.raises(AppError) as exc_info:
        compiler.compile(
            workspace_id="w1",
            plan_version_id="pv1",
            coverage_version_id="cv1",
            settings_version_id="s1",
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "RESEARCH_INPUT_COMPILE_FAILED"
    diagnostics = exc_info.value.details.get("diagnostics", [])
    plan_not_confirmed = [d for d in diagnostics if d["code"] == "PLAN_NOT_CONFIRMED"]
    assert len(plan_not_confirmed) >= 1


def test_compiler_rejects_stale_coverage(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.stale)

    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    with pytest.raises(AppError) as exc_info:
        compiler.compile(
            workspace_id="w1",
            plan_version_id="pv1",
            coverage_version_id="cv1",
            settings_version_id="s1",
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "RESEARCH_INPUT_COMPILE_FAILED"
    diagnostics = exc_info.value.details.get("diagnostics", [])
    stale = [d for d in diagnostics if d["code"] == "COVERAGE_STALE"]
    assert len(stale) >= 1


def test_compiler_rejects_plan_coverage_version_mismatch(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    plan_repo = ResearchPlanRepository(db_path)

    _create_plan_and_confirm(db_path)

    v2_content = _make_plan_content(title="V2 Plan")
    v2 = plan_repo.create_new_version("rp1", "w1", v2_content, "pv1", GenerationMethod.manual)

    _create_coverage(db_path, plan_version_id=v2.plan_version_id)

    coverage_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    with pytest.raises(AppError) as exc_info:
        compiler.compile(
            workspace_id="w1",
            plan_version_id="pv1",
            coverage_version_id="cv1",
            settings_version_id="s1",
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "RESEARCH_INPUT_COMPILE_FAILED"
    diagnostics = exc_info.value.details.get("diagnostics", [])
    mismatch = [d for d in diagnostics if d["code"] == "PLAN_COVERAGE_VERSION_MISMATCH"]
    assert len(mismatch) >= 1


def test_compiler_produces_stable_checksum(tmp_path: Path):
    db_path = _setup_db(tmp_path)
    _create_plan_and_confirm(db_path)
    _create_coverage(db_path, status=CoverageVersionStatus.confirmed)

    plan_repo = ResearchPlanRepository(db_path)
    coverage_repo = CoveragePlanRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    compiler = ResearchInputCompiler(
        plan_repo=plan_repo,
        coverage_repo=coverage_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=None,
        source_repo=None,
    )

    snapshot1 = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="s1",
    )
    snapshot2 = compiler.compile(
        workspace_id="w1",
        plan_version_id="pv1",
        coverage_version_id="cv1",
        settings_version_id="s1",
    )

    assert snapshot1.checksum == snapshot2.checksum
    assert snapshot1.snapshot_id == snapshot2.snapshot_id


def test_compiler_does_not_call_llm():
    import importlib
    module = importlib.import_module(
        "open_deep_research_app.research_control.application.research_input_compiler"
    )
    source = open(module.__file__).read()
    banned = [
        "llm_gateway",
        "langchain",
        "openai",
        "ChatOpenAI",
        "LLM",
        "chat_model",
        "anthropic",
        "tiktoken",
    ]
    for term in banned:
        assert term not in source, (
            f"Compiler module imports or references '{term}' — should not call LLM"
        )
