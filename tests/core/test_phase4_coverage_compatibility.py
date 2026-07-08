"""AgentX Core schema backward compatibility after Phase 4 extension."""

from __future__ import annotations

from datetime import UTC

from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan, CoveragePriority
from open_deep_research_app.research_control.domain.enums import (
    CoverageCategory as ProductCoverageCategory,
)
from open_deep_research_app.research_control.infrastructure.agentx_coverage_adapter import (
    CATEGORY_TO_EVIDENCE_TYPE,
    PRODUCT_TO_CORE_PRIORITY,
    AgentXCoverageAdapter,
)


class TestOldPayloadStillValidates:
    def test_old_coverage_item_minimal_fields(self):
        old_payload = {
            "coverage_id": "COV_001",
            "description": "Test coverage",
            "category": "background",
            "priority": "high",
            "expected_evidence_type": "external sources",
            "required_source_families": ["web"],
        }
        item = CoverageItem(**old_payload)
        assert item.coverage_id == "COV_001"
        assert item.description == "Test coverage"
        assert item.priority == CoveragePriority.HIGH
        assert item.semantic_key is None
        assert item.control_priority is None
        assert item.is_required is False
        assert item.dependencies == []
        assert item.acceptance_criteria == []
        assert item.minimum_evidence_count is None

    def test_old_coverage_item_with_legacy_fields(self):
        old_payload = {
            "coverage_id": "COV_005",
            "description": "Risk assessment",
            "category": "risk",
            "priority": "medium",
            "expected_evidence_type": "quantitative data",
            "required_source_families": ["arxiv", "pubmed"],
            "dependencies": ["COV_001"],
            "display_order": 5,
        }
        item = CoverageItem(**old_payload)
        assert item.coverage_id == "COV_005"
        assert item.semantic_key is None
        assert item.control_priority is None
        assert item.is_required is False

    def test_old_coverage_plan_payload_validates(self):
        old_plan_payload = {
            "plan_id": "sparse-plan-1",
            "research_brief": "Brief summary.",
            "planning_rationale": "Manual plan.",
            "coverage_items": [
                {
                    "coverage_id": "COV_001",
                    "description": "Background research",
                    "category": "background",
                    "priority": "high",
                    "expected_evidence_type": "factual_summary",
                    "required_source_families": ["web"],
                },
                {
                    "coverage_id": "COV_002",
                    "description": "Performance analysis",
                    "category": "performance",
                    "priority": "medium",
                    "expected_evidence_type": "quantitative_evidence",
                    "required_source_families": [],
                },
            ],
        }
        plan = CoveragePlan(**old_plan_payload)
        assert plan.plan_id == "sparse-plan-1"
        assert len(plan.coverage_items) == 2
        assert all(item.semantic_key is None for item in plan.coverage_items)
        assert all(item.control_priority is None for item in plan.coverage_items)
        assert all(item.is_required is False for item in plan.coverage_items)


class TestNewFieldsDefaults:
    def test_semantic_key_defaults_to_none(self):
        item = CoverageItem(
            coverage_id="COV_010",
            description="Test",
            category="method",
            expected_evidence_type="methodology",
        )
        assert item.semantic_key is None

    def test_control_priority_defaults_to_none(self):
        item = CoverageItem(
            coverage_id="COV_011",
            description="Test",
            category="risk",
            expected_evidence_type="risk_evidence",
        )
        assert item.control_priority is None

    def test_is_required_defaults_to_false(self):
        item = CoverageItem(
            coverage_id="COV_012",
            description="Test",
            category="market",
            expected_evidence_type="market_evidence",
        )
        assert item.is_required is False

    def test_semantic_key_can_be_set_explicitly(self):
        item = CoverageItem(
            coverage_id="COV_013",
            semantic_key="my.key",
            description="Test",
            category="background",
            expected_evidence_type="factual_summary",
        )
        assert item.semantic_key == "my.key"

    def test_control_priority_can_be_set_explicitly(self):
        item = CoverageItem(
            coverage_id="COV_014",
            control_priority="required",
            description="Test",
            category="risk",
            expected_evidence_type="risk_evidence",
        )
        assert item.control_priority == "required"

    def test_is_required_can_be_set_true(self):
        item = CoverageItem(
            coverage_id="COV_015",
            is_required=True,
            description="Test",
            category="comparison",
            expected_evidence_type="comparative_evidence",
        )
        assert item.is_required is True


class TestCategoryToEvidenceTypeMapping:
    ALL_CATEGORIES = [
        "background",
        "method",
        "comparison",
        "performance",
        "cost",
        "risk",
        "regulation",
        "market",
        "timeline",
        "limitation",
        "future",
        "custom",
    ]

    def test_all_12_categories_have_evidence_type(self):
        assert len(CATEGORY_TO_EVIDENCE_TYPE) == 12
        for cat in self.ALL_CATEGORIES:
            assert cat in CATEGORY_TO_EVIDENCE_TYPE, f"Missing evidence type for category: {cat}"

    def test_each_category_has_non_empty_evidence_type(self):
        for cat, ev_type in CATEGORY_TO_EVIDENCE_TYPE.items():
            assert isinstance(ev_type, str), f"Evidence type for {cat} must be a string"
            assert len(ev_type) > 0, f"Evidence type for {cat} must be non-empty"

    def test_product_coverage_category_matches_mapping_keys(self):
        product_categories = {c.value for c in ProductCoverageCategory}
        assert product_categories == set(CATEGORY_TO_EVIDENCE_TYPE.keys())

    def test_evidence_type_for_background(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["background"] == "factual_summary"

    def test_evidence_type_for_method(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["method"] == "methodology"

    def test_evidence_type_for_comparison(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["comparison"] == "comparative_evidence"

    def test_evidence_type_for_performance(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["performance"] == "quantitative_evidence"

    def test_evidence_type_for_cost(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["cost"] == "quantitative_evidence"

    def test_evidence_type_for_risk(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["risk"] == "risk_evidence"

    def test_evidence_type_for_regulation(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["regulation"] == "official_policy"

    def test_evidence_type_for_market(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["market"] == "market_evidence"

    def test_evidence_type_for_timeline(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["timeline"] == "temporal_evidence"

    def test_evidence_type_for_limitation(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["limitation"] == "limitation_evidence"

    def test_evidence_type_for_future(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["future"] == "forecast_evidence"

    def test_evidence_type_for_custom(self):
        assert CATEGORY_TO_EVIDENCE_TYPE["custom"] == "general_evidence"


class TestProductToCorePriorityMapping:
    def test_required_maps_to_high(self):
        assert PRODUCT_TO_CORE_PRIORITY["required"] == "high"

    def test_high_maps_to_high(self):
        assert PRODUCT_TO_CORE_PRIORITY["high"] == "high"

    def test_medium_maps_to_medium(self):
        assert PRODUCT_TO_CORE_PRIORITY["medium"] == "medium"

    def test_optional_maps_to_low(self):
        assert PRODUCT_TO_CORE_PRIORITY["optional"] == "low"

    def test_unknown_priority_defaults_to_medium(self):
        core_priority = CoveragePriority(PRODUCT_TO_CORE_PRIORITY.get("nonexistent", "medium"))
        assert core_priority == CoveragePriority.MEDIUM


class TestAdapterSemanticKeyMapping:
    def _make_product_item(self, key: str, idx: int, deps=None, priority=None):
        from open_deep_research_app.research_control.domain.enums import (
            CoveragePriority as ProductPriority,
        )
        from open_deep_research_app.research_control.domain.models import (
            CoverageItem as ProductCoverageItem,
        )

        return ProductCoverageItem(
            coverage_item_id=f"ci{idx}",
            item_key=key,
            title=f"Item {key}",
            description=f"Description {key}",
            category=ProductCoverageCategory.background,
            priority=priority if priority is not None else (ProductPriority.required if idx == 0 else ProductPriority.high),
            acceptance_criteria=["Must cover"],
            dependencies=deps or [],
            display_order=idx,
        )

    def _make_product_coverage(self, items):
        from datetime import datetime

        from open_deep_research_app.research_control.domain.enums import (
            CoverageVersionStatus,
            GenerationMethod,
        )
        from open_deep_research_app.research_control.domain.models import CoveragePlanVersion

        now = datetime.now(UTC)
        return CoveragePlanVersion(
            coverage_version_id="cv1",
            coverage_plan_id="cp1",
            workspace_id="w1",
            research_plan_id="rp1",
            plan_version_id="pv1",
            version_number=1,
            status=CoverageVersionStatus.confirmed,
            items=items,
            content_hash="abc",
            generation_method=GenerationMethod.manual,
            created_at=now,
            updated_at=now,
            confirmed_at=now,
        )

    def test_semantic_keys_map_to_cov_format(self):
        items = [
            self._make_product_item("impact", 0),
            self._make_product_item("method", 1),
            self._make_product_item("cost", 2),
        ]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert len(core_plan.coverage_items) == 3

        assert core_plan.coverage_items[0].coverage_id == "COV_001"
        assert core_plan.coverage_items[0].semantic_key == "impact"
        assert core_plan.coverage_items[1].coverage_id == "COV_002"
        assert core_plan.coverage_items[1].semantic_key == "method"
        assert core_plan.coverage_items[2].coverage_id == "COV_003"
        assert core_plan.coverage_items[2].semantic_key == "cost"

    def test_cov_ids_are_zero_padded_three_digits(self):
        items = [self._make_product_item(f"item_{i}", i) for i in range(12)]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].coverage_id == "COV_001"
        assert core_plan.coverage_items[9].coverage_id == "COV_010"
        assert core_plan.coverage_items[11].coverage_id == "COV_012"

    def test_dependencies_resolved_for_already_processed_items(self):
        items = [
            self._make_product_item("BASE", 0),
            self._make_product_item("DERIVED", 1, deps=["BASE"]),
        ]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].coverage_id == "COV_001"
        assert core_plan.coverage_items[0].semantic_key == "BASE"
        assert core_plan.coverage_items[0].dependencies == []
        assert core_plan.coverage_items[1].coverage_id == "COV_002"
        assert core_plan.coverage_items[1].semantic_key == "DERIVED"
        assert core_plan.coverage_items[1].dependencies == ["COV_001"]

    def test_forward_dependencies_preserved_as_semantic_keys(self):
        items = [
            self._make_product_item("A", 0, deps=["B"]),
            self._make_product_item("B", 1),
        ]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].dependencies == ["B"]
        assert core_plan.coverage_items[1].dependencies == []

    def test_dependencies_with_unknown_keys_preserved_as_is(self):
        items = [
            self._make_product_item("A", 0, deps=["UNKNOWN_KEY"]),
        ]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].dependencies == ["UNKNOWN_KEY"]

    def test_dependency_chain_with_sorted_order_resolves_backward(self):
        items = [
            self._make_product_item("Z", 0),
            self._make_product_item("Y", 1, deps=["Z"]),
            self._make_product_item("X", 2, deps=["Y"]),
        ]
        coverage = self._make_product_coverage(items)

        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].coverage_id == "COV_001"
        assert core_plan.coverage_items[0].dependencies == []
        assert core_plan.coverage_items[1].coverage_id == "COV_002"
        assert core_plan.coverage_items[1].dependencies == ["COV_001"]
        assert core_plan.coverage_items[2].coverage_id == "COV_003"
        assert core_plan.coverage_items[2].dependencies == ["COV_002"]

    def test_is_required_true_for_required_priority(self):
        from open_deep_research_app.research_control.domain.enums import (
            CoveragePriority as ProductPriority,
        )

        items = [
            self._make_product_item("required_item", 0, priority=ProductPriority.required),
        ]

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].is_required is True
        assert core_plan.coverage_items[0].control_priority == "required"
        assert core_plan.coverage_items[0].priority == CoveragePriority.HIGH

    def test_is_required_false_for_high_priority(self):
        from open_deep_research_app.research_control.domain.enums import (
            CoveragePriority as ProductPriority,
        )

        items = [
            self._make_product_item("high_item", 0, priority=ProductPriority.high),
        ]

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].is_required is False
        assert core_plan.coverage_items[0].control_priority == "high"
        assert core_plan.coverage_items[0].priority == CoveragePriority.HIGH

    def test_evidence_type_is_mapped_from_category(self):
        items = [
            self._make_product_item("risk_item", 0),
        ]
        items[0].category = ProductCoverageCategory.risk

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].expected_evidence_type == "risk_evidence"

    def test_adapter_preserves_source_families(self):
        items = [self._make_product_item("src", 0)]
        items[0].required_source_families = ["web", "arxiv"]

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].required_source_families == ["web", "arxiv"]

    def test_adapter_preserves_key_question_keys(self):
        items = [self._make_product_item("kq", 0)]
        items[0].related_key_question_keys = ["impact", "method"]

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].related_key_question_keys == ["impact", "method"]

    def test_adapter_preserves_expected_output(self):
        items = [self._make_product_item("out", 0)]
        items[0].expected_output = "Summary table"

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, _ = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.coverage_items[0].expected_output == "Summary table"

    def test_core_plan_field_completeness(self):
        items = [self._make_product_item("full", 0)]

        coverage = self._make_product_coverage(items)
        adapter = AgentXCoverageAdapter()
        core_plan, diags, key_map = adapter.compile(coverage)

        assert len(diags) == 0
        assert core_plan.plan_id == "cv1"
        assert core_plan.research_brief == ""
        assert core_plan.planning_rationale == "Compiled from product Coverage Plan Version."
        assert key_map == {"full": "COV_001"}
