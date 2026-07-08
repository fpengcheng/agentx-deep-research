"""LLM evaluator for adaptive task search — decides whether to continue or stop."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.task_search.prompts import TASK_SEARCH_EVALUATOR_PROMPT
from open_deep_research.task_search.schemas import SearchAction, SearchRound, TaskSearchDecision
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    prepare_structured_output_messages,
)


def _describe_mcp_tools(configurable: Configuration) -> str:
    """Build a human-readable MCP tool list for the evaluator prompt."""
    if configurable.mcp_config is None:
        return "No MCP tools configured."
    tool_names = configurable.mcp_config.tools or []
    if not tool_names:
        return "No MCP tools configured."
    return f"MCP server at {configurable.mcp_config.url or '(unknown)'} exposes: " + ", ".join(tool_names)


def _build_evidence_summary(evidence_rows: list[dict[str, Any]]) -> str:
    """Summarize accumulated evidence for the evaluator prompt."""
    if not evidence_rows:
        return "(no evidence yet)"

    lines: list[str] = []
    for index, row in enumerate(evidence_rows, start=1):
        lines.append(
            f"[E{row.get('id', index)}] {row.get('title', 'Untitled')}\n"
            f"  Source: {row.get('source_url', '(none)')}\n"
            f"  Provider: {row.get('search_provider', 'unknown')}\n"
            f"  Snippet: {str(row.get('summary', row.get('chunk_text', '')))[:300]}"
        )
    return "\n".join(lines)


def _build_search_history(rounds: list[SearchRound]) -> str:
    """Format search history for the evaluator prompt."""
    if not rounds:
        return "(no search history)"

    lines: list[str] = []
    for r in rounds:
        lines.append(
            f"Round {r.round}: query='{r.query}', "
            f"status={r.retrieval_status}, "
            f"provider={r.provider}, "
            f"sources={r.source_count}, "
            f"effective={r.effective_source_count}, "
            f"fallback={r.fallback_used}"
        )
    return "\n".join(lines)


async def evaluate_and_decide(
    *,
    task: ResearchTask,
    accumulated_evidence: list[dict[str, Any]],
    search_rounds: list[SearchRound],
    configurable: Configuration,
    config: RunnableConfig,
) -> TaskSearchDecision:
    """Ask the LLM to evaluate evidence sufficiency and decide the next step.

    Returns a TaskSearchDecision with action='stop', 'search', or 'call_tool'.
    """

    model_name = configurable.task_search_model or configurable.research_model
    round_count = len(search_rounds)
    max_rounds = configurable.max_task_search_rounds

    prompt = TASK_SEARCH_EVALUATOR_PROMPT.format(
        task_id=task.task_id,
        task_title=task.title,
        task_type=task.task_type,
        task_objective=task.objective,
        task_query=task.query,
        expected_output=json.dumps(task.expected_output, ensure_ascii=False),
        coverage_ids=", ".join(task.coverage_ids) if task.coverage_ids else "(none)",
        search_history=_build_search_history(search_rounds),
        evidence_summary=_build_evidence_summary(accumulated_evidence),
        round_count=round_count + 1,  # +1 because we're evaluating FOR the next round
        max_rounds=max_rounds,
        mcp_tools_description=_describe_mcp_tools(configurable),
    )

    try:
        model = (
            build_chat_model(
                model_name,
                configurable.research_model_max_tokens,
                get_api_key_for_model(model_name, config),
                tags=["langsmith:nostream"],
            )
            .with_structured_output(
                # We use a lightweight JSON schema here instead of a Pydantic model
                # to keep the evaluator fast and tokens low.
                {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["stop", "search", "call_tool"]},
                        "new_query": {"type": "string"},
                        "tool_name": {"type": "string"},
                        "tool_args": {"type": "object"},
                        "reasoning": {"type": "string"},
                    },
                    "required": ["action", "reasoning"],
                },
                **get_structured_output_kwargs(model_name),
            )
            .with_retry(stop_after_attempt=2)
        )
        result = await model.ainvoke(
            prepare_structured_output_messages(
                model_name,
                [HumanMessage(content=prompt)],
            )
        )
    except Exception as exc:
        return TaskSearchDecision(
            action=SearchAction.STOP,
            reasoning=(
                "Adaptive task-search evaluator unavailable; keeping the "
                f"single-round DAG task result. Error: {exc}"
            ),
        )

    action_str = str(result.get("action", "stop")).strip().lower()
    if action_str not in {"stop", "search", "call_tool"}:
        action_str = "stop"

    return TaskSearchDecision(
        action=SearchAction(action_str),
        new_query=str(result.get("new_query", "")).strip(),
        tool_name=str(result.get("tool_name", "")).strip(),
        tool_args=result.get("tool_args") or {},
        reasoning=str(result.get("reasoning", "")).strip(),
    )
