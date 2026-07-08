"""LLM gateway for Plan and Coverage draft generation."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field, model_validator

from open_deep_research.configuration import Configuration
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    prepare_structured_output_messages,
)
from open_deep_research_app.research_control.domain.models import (
    ResearchPlanContent,
)

logger = logging.getLogger(__name__)

PLAN_DRAFT_PROMPT = """You are a research planner. Your task is to turn a user's research question into a detailed Research Plan.

Today's date: {date}

<Available Workspace Sources>
{source_catalog}
</Available Workspace Sources>

<Recent Conversation Context>
{conversation_context}
</Recent Conversation Context>

<User Research Question>
{research_question}
</User Research Question>

<User Constraints>
{user_constraints}
</User Constraints>

<Rules>
1. You only generate a research specification draft. You do NOT answer the research question.
2. Do NOT output factual research conclusions.
3. Do NOT pretend to have searched for sources.
4. Do NOT generate citations.
5. Do NOT generate DAG tasks.
6. When scope, timeframe, geography, or target definitions are unclear, generate open PlanClarification entries.
7. Do NOT assume answers to unclear aspects.
8. Ensure every required/high key question is specific and answerable.
9. Output valid structured JSON matching the ResearchPlanContent schema.
10. Use stable semantic keys for key_questions (e.g., technical_routes, market_timeline).
11. For compound questions, split the request into distinct key_questions instead of one broad catch-all question.
12. If the user asks for differences, connections, innovations, and problems addressed, represent those as separate key_questions.
</Rules>

Generate a complete ResearchPlanContent JSON object."""

COVERAGE_DRAFT_PROMPT = """You are a coverage planner. Your task is to create a Coverage specification from a confirmed Research Plan.

<Research Plan>
{research_plan}
</Research Plan>

<Rules>
1. Each CoverageItem expresses a research requirement, NOT an execution task.
2. Do NOT generate search keywords.
3. Do NOT generate tool calls.
4. Do NOT generate task_ids.
5. Do NOT generate execution status.
6. Every required/high Key Question from the plan MUST be mapped.
7. Every CoverageItem MUST have acceptance criteria.
8. Dependencies must use other item_keys.
9. Do NOT skip coverage dimensions just because workspace sources exist.
10. Coverage defines what SHOULD be researched, not what is already available.
11. Use stable semantic item_keys (matching the plan's key_question keys where appropriate).
12. Do NOT assume a one-to-one mapping between Key Questions and CoverageItems.
13. Split broad or compound Key Questions into multiple focused CoverageItems when needed.
14. For comparison questions, include separate CoverageItems for definitions, differences, connections, innovations, addressed problems, limitations, and evidence quality when applicable.
15. Output valid structured JSON.
</Rules>

Generate a Coverage draft JSON with items array. Each item MUST have: title, description, item_key, acceptance_criteria, priority, required_source_families, minimum_evidence_count."""


def generate_plan_draft(
    research_question: str,
    config,
    *,
    source_catalog: str = "",
    conversation_context: str = "No prior conversation.",
    user_constraints: str = "",
) -> ResearchPlanContent:
    from datetime import datetime

    configurable = Configuration.from_runnable_config(config)
    model = build_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        get_api_key_for_model(configurable.research_model, config),
        tags=["langsmith:nostream"],
    ).with_structured_output(
        ResearchPlanContent,
        **get_structured_output_kwargs(configurable.research_model),
    )
    prompt = PLAN_DRAFT_PROMPT.format(
        date=datetime.now().strftime("%Y-%m-%d"),
        source_catalog=source_catalog or "No workspace sources available.",
        conversation_context=conversation_context,
        research_question=research_question,
        user_constraints=user_constraints or "None provided.",
    )
    messages = prepare_structured_output_messages(
        configurable.research_model,
        [HumanMessage(content=prompt)],
    )
    return model.invoke(messages)


def generate_coverage_draft(
    plan_content: ResearchPlanContent,
    config,
) -> list[dict]:

    import json as _json

    configurable = Configuration.from_runnable_config(config)

    plan_text = _json.dumps(
        plan_content.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    )

    model = build_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        get_api_key_for_model(configurable.research_model, config),
        tags=["langsmith:nostream"],
    )

    prompt = COVERAGE_DRAFT_PROMPT.format(
        research_plan=plan_text,
    )
    messages = prepare_structured_output_messages(
        configurable.research_model,
        [HumanMessage(content=prompt)],
    )

    class CoverageDraftResult(BaseModel):
        items: list[dict] = Field(default_factory=list)
        coverage: dict[str, Any] | None = None

        @model_validator(mode="after")
        def flatten_coverage_wrapper(self) -> CoverageDraftResult:
            if self.coverage and isinstance(self.coverage, dict) and "items" in self.coverage:
                self.items = self.coverage["items"]
            return self


    structured_model = model.with_structured_output(
        CoverageDraftResult,
        **get_structured_output_kwargs(configurable.research_model),
    )
    result = structured_model.invoke(messages)
    return result.items
