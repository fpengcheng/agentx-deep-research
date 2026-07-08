"""LLM planner for generating static research DAG plans."""

from __future__ import annotations

import json
import re
from hashlib import sha1

from langchain_core.messages import HumanMessage

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research.dag.task_schema import DAGPlan, DAGTaskPlan, TaskExpectedOutput
from open_deep_research.prompts import dag_planner_prompt
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    get_today_str,
    prepare_structured_output_messages,
)


def build_dag_planner(configurable: Configuration, config):
    """Build the structured-output model used for DAG planning."""

    return (
        build_chat_model(
            configurable.research_model,
            configurable.research_model_max_tokens,
            get_api_key_for_model(configurable.research_model, config),
            tags=["langsmith:nostream"],
        )
        .with_structured_output(DAGPlan, **get_structured_output_kwargs(configurable.research_model))
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )


def _compact_text(value: str, *, max_words: int) -> str:
    words = re.sub(r"\s+", " ", value).strip().split()
    return " ".join(words[:max_words])


def _fallback_task_rule(configurable: Configuration) -> str:
    if not getattr(configurable, "enable_fallback_dag_tasks", False):
        return "Set fallback_tasks to an empty list."
    return (
        "Include at most 2 fallback_tasks total. They must use IDs F1, F2, have "
        "no dependencies, and use a different search query for high-priority gaps."
    )


def _fallback_tasks_schema(configurable: Configuration) -> str:
    if not getattr(configurable, "enable_fallback_dag_tasks", False):
        return "[]"
    return (
        '[{"task_id":"F1","title":"string","task_type":"research",'
        '"objective":"string","query":"string","dependencies":[],'
        '"dependency_reason":"backup for coverage gap",'
        '"expected_output":{"summary":"string","must_include":["string"],'
        '"output_format":"structured_research_summary"},'
        '"priority":"high","coverage_ids":["COV_001"],'
        '"preferred_source_families":["web","memory"]}]'
    )


def _coverage_items_for_fallback(
    research_brief: str,
    coverage_plan: CoveragePlan | None,
) -> list[tuple[str, str, str]]:
    if coverage_plan is not None:
        priority_order = {"high": 0, "medium": 1, "low": 2}
        items = sorted(
            coverage_plan.coverage_items,
            key=lambda item: priority_order.get(
                str(item.priority).split(".")[-1].lower(),
                1,
            ),
        )
        return [
            (
                item.coverage_id,
                item.description,
                item.category or "research",
            )
            for item in items
        ]

    normalized = re.sub(r"\s+", " ", research_brief).strip()
    if not normalized:
        normalized = "Answer the user's research question comprehensively."
    pieces = [
        piece.strip(" -:：")
        for piece in re.split(r"[;；。.!?？]|\b(?:and|or)\b|，|,", normalized)
        if len(piece.strip(" -:：")) >= 10
    ]
    if not pieces:
        pieces = [
            "Define the research problem and background.",
            "Gather evidence for the requested dimensions.",
            "Compare findings and practical implications.",
        ]
    return [
        (f"COV_{index:03d}", description, "research")
        for index, description in enumerate(pieces[:6], start=1)
    ]


def build_fallback_dag_plan(
    *,
    research_brief: str,
    configurable: Configuration,
    coverage_plan: CoveragePlan | None = None,
    failure_reason: str | None = None,
) -> DAGPlan:
    """Build a compact executable DAG when structured DAG planning fails."""

    max_tasks = max(2, int(getattr(configurable, "max_dag_tasks", 8) or 8))
    max_research_tasks = max(1, max_tasks - 1)
    coverage_items = _coverage_items_for_fallback(research_brief, coverage_plan)[
        :max_research_tasks
    ]
    digest = sha1(research_brief.encode("utf-8")).hexdigest()[:8]
    tasks: list[DAGTaskPlan] = []
    for index, (coverage_id, description, category) in enumerate(
        coverage_items,
        start=1,
    ):
        compact_description = _compact_text(description, max_words=18)
        tasks.append(
            DAGTaskPlan(
                task_id=f"T{index}",
                title=_compact_text(compact_description, max_words=8)
                or f"Research {coverage_id}",
                task_type="research",
                objective=(
                    "Gather source-backed evidence for "
                    f"{_compact_text(description, max_words=24)}"
                ),
                query=_compact_text(description, max_words=14),
                dependencies=[],
                dependency_reason="Root evidence-gathering task.",
                expected_output=TaskExpectedOutput(
                    summary=f"Evidence for {category}.",
                    must_include=[
                        "key facts",
                        "source URLs",
                        "limitations",
                    ],
                ),
                priority="high" if index <= 3 else "medium",
                coverage_ids=[coverage_id],
                preferred_source_families=list(
                    getattr(configurable, "retrieval_source_families", None)
                    or ["web", "memory"]
                ),
            )
        )

    dependency_ids = [task.task_id for task in tasks]
    all_coverage_ids = sorted(
        {
            coverage_id
            for coverage_id, _description, _category in coverage_items
        }
    )
    tasks.append(
        DAGTaskPlan(
            task_id="T_SYN",
            title="Synthesize findings",
            task_type="synthesis",
            objective="Synthesize task findings into a complete evidence-backed answer.",
            query=_compact_text(research_brief, max_words=16),
            dependencies=dependency_ids,
            dependency_reason="Requires outputs from all evidence-gathering tasks.",
            expected_output=TaskExpectedOutput(
                summary="Integrated synthesis for final writer.",
                must_include=[
                    "comparisons",
                    "evidence gaps",
                    "practical implications",
                ],
            ),
            priority="high",
            coverage_ids=all_coverage_ids,
            preferred_source_families=list(
                getattr(configurable, "retrieval_source_families", None)
                or ["web", "memory"]
            ),
        )
    )

    fallback_tasks: list[DAGTaskPlan] = []
    if getattr(configurable, "enable_fallback_dag_tasks", False):
        for index, (coverage_id, description, _category) in enumerate(
            coverage_items[:2],
            start=1,
        ):
            fallback_tasks.append(
                DAGTaskPlan(
                    task_id=f"F{index}",
                    title=f"Alternate {coverage_id}",
                    task_type="research",
                    objective=(
                        "Use alternate keywords to repair weak evidence for "
                        f"{_compact_text(description, max_words=18)}"
                    ),
                    query=" ".join(
                        [
                            _compact_text(description, max_words=10),
                            "official documentation analysis",
                        ]
                    ).strip(),
                    dependencies=[],
                    dependency_reason="Backup for a high-priority coverage gap.",
                    expected_output=TaskExpectedOutput(
                        summary="Backup evidence for coverage gap.",
                        must_include=["alternate sources", "source URLs"],
                    ),
                    priority="high",
                    coverage_ids=[coverage_id],
                    preferred_source_families=list(
                        getattr(configurable, "retrieval_source_families", None)
                        or ["web", "memory"]
                    ),
                )
            )

    rationale = "Fallback DAG generated because structured DAG planning failed."
    if failure_reason:
        rationale = f"{rationale} Reason: {_compact_text(failure_reason, max_words=18)}"
    return DAGPlan(
        plan_id=f"dag_fallback_{digest}",
        user_goal=_compact_text(research_brief, max_words=28),
        planning_rationale=rationale,
        tasks=tasks,
        open_questions=[],
        coverage_plan_id=coverage_plan.plan_id if coverage_plan is not None else None,
        fallback_tasks=fallback_tasks,
    )


async def generate_dag_plan(
    *,
    research_brief: str,
    configurable: Configuration,
    config,
    coverage_plan: CoveragePlan | None = None,
) -> DAGPlan:
    """Generate a static DAG plan from the research brief."""

    prompt = dag_planner_prompt.format(
        research_brief=research_brief,
        coverage_plan=(
            json.dumps(
                coverage_plan.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            )
            if coverage_plan is not None
            else "No coverage plan provided."
        ),
        max_dag_tasks=configurable.max_dag_tasks,
        date=get_today_str(),
        fallback_task_rule=_fallback_task_rule(configurable),
        fallback_tasks_schema=_fallback_tasks_schema(configurable),
    )
    try:
        planner = build_dag_planner(configurable, config)
        return await planner.ainvoke(
            prepare_structured_output_messages(
                configurable.research_model,
                [HumanMessage(content=prompt)],
            )
        )
    except Exception as exc:
        return build_fallback_dag_plan(
            research_brief=research_brief,
            configurable=configurable,
            coverage_plan=coverage_plan,
            failure_reason=str(exc),
        )
