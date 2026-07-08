"""Coverage planner for turning a research brief into explicit requirements."""

from __future__ import annotations

import re
from uuid import uuid4

from langchain_core.messages import HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import (
    CoverageItem,
    CoveragePlan,
    CoveragePriority,
)
from open_deep_research.prompts import coverage_planner_prompt
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    get_today_str,
    prepare_structured_output_messages,
)


def _split_brief_dimensions(research_brief: str) -> list[str]:
    """Extract useful coverage dimensions when model planning is unavailable."""

    normalized = re.sub(r"\s+", " ", research_brief).strip()
    if not normalized:
        return ["Answer the user's research question comprehensively."]

    separators = r"[;；。.!?？]|\b(?:and|or)\b|，|,"
    pieces = [piece.strip(" -:：") for piece in re.split(separators, normalized)]
    dimensions = [piece for piece in pieces if len(piece) >= 10]
    if len(dimensions) < 3:
        dimensions = [
            "Define the research problem and relevant background.",
            "Gather evidence for the main requested dimensions.",
            "Compare findings, limitations, and practical implications.",
            "Synthesize an answer that follows all user instructions.",
        ]
    return dimensions[:8]


def build_fallback_coverage_plan(research_brief: str) -> CoveragePlan:
    """Build a deterministic coverage plan so DAG runs do not fail on planner issues."""

    dimensions = _split_brief_dimensions(research_brief)
    items: list[CoverageItem] = []
    for index, dimension in enumerate(dimensions, start=1):
        priority = (
            CoveragePriority.HIGH
            if index <= min(3, len(dimensions))
            else CoveragePriority.MEDIUM
        )
        category = "synthesis_requirement" if index == len(dimensions) else "background"
        items.append(
            CoverageItem(
                coverage_id=f"COV_{index:03d}",
                description=dimension,
                category=category,
                priority=priority,
                expected_evidence_type="external sources and task findings",
                required_source_families=["web", "memory"],
            )
        )

    return CoveragePlan(
        plan_id=f"coverage_{uuid4().hex[:8]}",
        research_brief=research_brief,
        planning_rationale=(
            "Fallback coverage plan generated from the research brief because "
            "structured coverage planning was unavailable."
        ),
        coverage_items=items,
    )


async def generate_coverage_plan(
    *,
    research_brief: str,
    configurable: Configuration,
    config,
) -> CoveragePlan:
    """Generate a coverage plan with a deterministic fallback for resilience."""

    try:
        planner = (
            build_chat_model(
                configurable.research_model,
                configurable.research_model_max_tokens,
                get_api_key_for_model(configurable.research_model, config),
                tags=["langsmith:nostream"],
            )
            .with_structured_output(
                CoveragePlan,
                **get_structured_output_kwargs(configurable.research_model),
            )
            .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
        )
        prompt = coverage_planner_prompt.format(
            research_brief=research_brief,
            max_coverage_items=configurable.max_coverage_items,
            date=get_today_str(),
        )
        plan = await planner.ainvoke(
            prepare_structured_output_messages(
                configurable.research_model,
                [HumanMessage(content=prompt)],
            )
        )
        return plan
    except Exception:
        return build_fallback_coverage_plan(research_brief)
