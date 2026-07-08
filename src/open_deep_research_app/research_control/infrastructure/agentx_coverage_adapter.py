"""Adapter from Phase 4 product Coverage to AgentX Core CoveragePlan."""

from __future__ import annotations

import logging
from uuid import uuid4

from open_deep_research.coverage.schemas import (
    CoverageItem as CoreCoverageItem,
)
from open_deep_research.coverage.schemas import (
    CoveragePlan as CoreCoveragePlan,
)
from open_deep_research.coverage.schemas import (
    CoveragePriority as CoreCoveragePriority,
)
from open_deep_research_app.research_control.domain.models import (
    CompileDiagnostic,
    CoveragePlanVersion,
)

logger = logging.getLogger(__name__)

PRODUCT_TO_CORE_PRIORITY = {
    "required": "high",
    "high": "high",
    "medium": "medium",
    "optional": "low",
}

CATEGORY_TO_EVIDENCE_TYPE: dict[str, str] = {
    "background": "factual_summary",
    "method": "methodology",
    "comparison": "comparative_evidence",
    "performance": "quantitative_evidence",
    "cost": "quantitative_evidence",
    "risk": "risk_evidence",
    "regulation": "official_policy",
    "market": "market_evidence",
    "timeline": "temporal_evidence",
    "limitation": "limitation_evidence",
    "future": "forecast_evidence",
    "custom": "general_evidence",
}


def _semantic_key_to_cov_id(semantic_key: str, index: int) -> str:
    return f"COV_{index + 1:03d}"


class AgentXCoverageAdapter:
    def compile(
        self,
        coverage_version: CoveragePlanVersion,
    ) -> tuple[CoreCoveragePlan, list[CompileDiagnostic], dict[str, str]]:
        diagnostics: list[CompileDiagnostic] = []
        key_to_id: dict[str, str] = {}

        core_items = []
        for idx, item in enumerate(sorted(coverage_version.items, key=lambda i: i.display_order)):
            cov_id = _semantic_key_to_cov_id(item.item_key, idx)
            key_to_id[item.item_key] = cov_id

            try:
                core_priority = CoreCoveragePriority(
                    PRODUCT_TO_CORE_PRIORITY.get(item.priority.value, "medium")
                )
            except ValueError:
                core_priority = CoreCoveragePriority.MEDIUM

            evidence_type = CATEGORY_TO_EVIDENCE_TYPE.get(
                item.category.value, "general_evidence"
            )

            translated_deps = [
                key_to_id.get(dep, dep) for dep in item.dependencies
            ]

            source_families = list(item.required_source_families) or ["web"]

            core_item = CoreCoverageItem(
                coverage_id=cov_id,
                semantic_key=item.item_key,
                title=item.title,
                description=item.description,
                category=item.category.value,
                priority=core_priority,
                control_priority=item.priority.value,
                is_required=(item.priority.value == "required"),
                rationale=item.rationale,
                expected_evidence_type=evidence_type,
                required_source_families=source_families,
                acceptance_criteria=list(item.acceptance_criteria),
                minimum_evidence_count=item.minimum_evidence_count,
                dependencies=translated_deps,
                related_key_question_keys=list(item.related_key_question_keys),
                expected_output=item.expected_output,
                display_order=item.display_order,
            )
            core_items.append(core_item)

        payload = {
            "plan_id": coverage_version.coverage_version_id,
            "research_brief": "",
            "planning_rationale": "Compiled from product Coverage Plan Version.",
            "coverage_items": [item.model_dump(mode="json") for item in core_items],
        }

        try:
            core_plan = CoreCoveragePlan(**payload)
        except Exception as exc:
            diagnostics.append(CompileDiagnostic(
                code="AGENTX_COVERAGE_SCHEMA_INVALID",
                severity="error",
                object_type="coverage_plan_version",
                object_id=coverage_version.coverage_version_id,
                message=str(exc),
            ))
            dummy_plan = CoreCoveragePlan(
                plan_id=uuid4().hex[:8],
                research_brief="",
                planning_rationale="",
                coverage_items=[],
            )
            return dummy_plan, diagnostics, {}

        return core_plan, diagnostics, key_to_id
