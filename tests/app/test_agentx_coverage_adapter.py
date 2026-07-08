"""Tests for AgentX Coverage Adapter and Compiler."""

from __future__ import annotations

from datetime import UTC, datetime

from open_deep_research.coverage.schemas import CoverageItem as CoreCoverageItem
from open_deep_research_app.research_control.application.research_input_compiler import (
    render_research_brief,
)
from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory,
    CoveragePriority,
    CoverageVersionStatus,
    GenerationMethod,
    PlanVersionStatus,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageItem,
    CoveragePlanVersion,
    KeyResearchQuestion,
    ResearchPlanContent,
    ResearchPlanVersion,
    ResearchScope,
)
from open_deep_research_app.research_control.infrastructure.agentx_coverage_adapter import (
    AgentXCoverageAdapter,
)


def _utc_now():
    return datetime.now(UTC)


def _make_product_items(*item_keys) -> list[CoverageItem]:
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
            required_source_families=["web"],
            minimum_evidence_count=2,
            related_key_question_keys=[key],
            display_order=idx,
        ))
    return items


def test_adapter_maps_product_to_core():
    items = _make_product_items("impact", "method")
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.confirmed,
        items=items, content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    adapter = AgentXCoverageAdapter()
    core_plan, diags, _ = adapter.compile(coverage)
    assert len(diags) == 0
    assert core_plan.plan_id == coverage.coverage_version_id
    assert len(core_plan.coverage_items) == 2
    assert core_plan.coverage_items[0].coverage_id == "COV_001"
    assert core_plan.coverage_items[0].semantic_key == "impact"
    assert core_plan.coverage_items[0].title == "Item impact"
    assert core_plan.coverage_items[0].priority.value == "high"
    assert core_plan.coverage_items[0].minimum_evidence_count == 2


def test_adapter_preserves_acceptance_criteria():
    items = _make_product_items("impact")
    items[0].acceptance_criteria = ["C1", "C2"]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.confirmed,
        items=items, content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    adapter = AgentXCoverageAdapter()
    core_plan, diags, _ = adapter.compile(coverage)
    assert len(diags) == 0
    assert core_plan.coverage_items[0].acceptance_criteria == ["C1", "C2"]


def test_adapter_maps_dependencies():
    items = _make_product_items("A", "B")
    items[0].dependencies = ["B"]
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.confirmed,
        items=items, content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    adapter = AgentXCoverageAdapter()
    core_plan, diags, _ = adapter.compile(coverage)
    assert core_plan.coverage_items[0].dependencies == ["B"]


def test_adapter_core_model_validate():
    items = _make_product_items("impact")
    coverage = CoveragePlanVersion(
        coverage_version_id="cv1", coverage_plan_id="cp1",
        workspace_id="w1", research_plan_id="rp1",
        plan_version_id="pv1", version_number=1,
        status=CoverageVersionStatus.confirmed,
        items=items, content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    adapter = AgentXCoverageAdapter()
    core_plan, diags, _ = adapter.compile(coverage)
    assert len(diags) == 0
    assert isinstance(core_plan.coverage_items[0], CoreCoverageItem)


def test_adapter_old_core_payload_still_validates():
    old_payload = {
        "coverage_id": "COV_001",
        "description": "Test coverage",
        "category": "background",
        "priority": "high",
        "expected_evidence_type": "external sources",
        "required_source_families": ["web"],
    }
    item = CoreCoverageItem(**old_payload)
    assert item.coverage_id == "COV_001"
    assert item.acceptance_criteria == []
    assert item.dependencies == []
    assert item.minimum_evidence_count is None


def test_render_research_brief():
    plan = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=ResearchPlanContent(
            title="Test Report",
            research_question="What is X?",
            objective="Understand X.",
            background="X is important.",
            scope=ResearchScope(time_range="2020-2025", depth="deep"),
            exclusions=["Skip Y"],
            key_questions=[
                KeyResearchQuestion(key="impact", question="What is the impact?",
                                    priority=CoveragePriority.required),
            ],
        ),
        content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    brief = render_research_brief(plan)
    assert "# Research Question" in brief
    assert "What is X?" in brief
    assert "# Objective" in brief
    assert "Understand X." in brief
    assert "# Background" in brief
    assert "X is important." in brief
    assert "# Scope" in brief
    assert "deep" in brief
    assert "# Exclusions" in brief
    assert "Skip Y" in brief
    assert "# Key Research Questions" in brief
    assert "[REQUIRED]" in brief


def test_render_research_brief_no_optional_fields():
    plan = ResearchPlanVersion(
        plan_version_id="pv1", research_plan_id="rp1", workspace_id="w1",
        version_number=1, status=PlanVersionStatus.confirmed,
        content=ResearchPlanContent(
            title="Test",
            research_question="Q?",
            objective="O.",
            key_questions=[KeyResearchQuestion(key="k", question="Q?", priority=CoveragePriority.required)],
        ),
        content_hash="abc",
        generation_method=GenerationMethod.manual,
        created_at=_utc_now(), updated_at=_utc_now(), confirmed_at=_utc_now(),
    )
    brief = render_research_brief(plan)
    assert "# Background" not in brief
    assert "# Exclusions" not in brief
    assert "# Assumptions" not in brief
